"""Where the money of a period came from and where it went, for the flow (Sankey) chart.

Three columns: the sources of income (or a draw on balances when more went out than came in), three
groups (bills and housing, everyday spending, saved and invested), and the categories and
destinations inside each group. Own transfers are left out (the spending report's rules); what
was paid into savings and investment accounts counts as saved, and what is left over stays
visible as "Left in accounts". Every node's inflow equals its outflow, to the penny.

Every chart takes a view (`household`, `joint` or `member:<id>`, see njord.reporting.views): a
member sees their share of each payment by the owner shares of its account. Own transfers are
found on all the household's rows first, so a transfer between two accounts stays out in every
view even when only one side of it is in the view.

For a single month each node also carries `usual_minor`: the median of the same node over the
complete months among the six before it that hold any money (None with fewer than three). The
past months are folded like the month shown, so "Other" holds the same categories in each.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.dates import month_end
from njord.ledger.snapshots import NotFound
from njord.models import Account, BankTransaction
from njord.reporting.internal import name_words
from njord.reporting.payees import payee
from njord.reporting.spending import (
    UNCATEGORISED,
    Rows,
    _month_start,
    add_months,
    latest_complete_month,
    usual_months,
    usual_of,
    vs_usual,
    weighted,
)
from njord.reporting.views import HOUSEHOLD, ViewShares

MAX_SOURCES = 4
MAX_PER_GROUP = 5
HOUSING = {"Housing", "Bills", "Insurance", "Tax", "Finances"}
GROUPS = (
    ("housing", "Bills and housing"),
    ("everyday", "Everyday spending"),
    ("saved", "Saved and invested"),
)
LEFT = "Left in accounts"
OTHER = "Other"
OTHER_SOURCES = "Other sources"
OTHER_SAVINGS = "Other savings"
DRAWN = "Drawn from balances"
FOLDED = {"housing": OTHER, "everyday": OTHER, "saved": OTHER_SAVINGS}
_WORDS = re.compile(r"[A-Za-z]+")


def apportion(amount: int, weights: list[int]) -> list[int]:
    """Split `amount` in proportion to integer weights; the parts add up to it exactly."""
    total = sum(weights)
    if total <= 0 or amount <= 0:
        return [0] * len(weights)
    parts = [amount * w // total for w in weights]
    order = sorted(range(len(weights)), key=lambda i: (-(amount * weights[i] % total), i))
    for i in order[: amount - sum(parts)]:
        parts[i] += 1
    return parts


def resolve_period(s: Session, end: date, period: str, currency: str) -> tuple[date, int]:
    """(last day, months) for "latest" (the newest month whose statements run to its end),
    "previous" (the one before it) or "year" (twelve months ending on `end`)."""
    if period == "year":
        return end, 12
    latest = latest_complete_month(s, end, currency)
    chosen = add_months(latest, -1) if period == "previous" else latest
    return month_end(chosen), 1


def _top(items: dict[str, int], keep: int, other: str) -> dict[str, int]:
    """The biggest `keep` entries; everything else folds into one `other` entry."""
    ordered = sorted(items.items(), key=lambda kv: (-kv[1], kv[0]))
    if len(ordered) <= keep:
        return dict(ordered)
    folded = dict(ordered[:keep])
    folded[other] = sum(v for _, v in ordered[keep:])
    return folded


def _fold(items: dict[str, int], kept: frozenset[str], other: str) -> dict[str, int]:
    """The entries named in `kept`; everything else folds into one `other` entry."""
    ordered = sorted(items.items(), key=lambda kv: (-kv[1], kv[0]))
    out = {k: v for k, v in ordered if k in kept}
    rest = [v for k, v in ordered if k not in kept]
    if rest:
        out[other] = sum(rest)
    return out


@dataclass(frozen=True)
class Tagged:
    """A payment and the place it takes in the flow: what kind, which group, and its label."""

    tx: BankTransaction
    kind: str  # "income", "spent" or "saved"
    group: str | None  # "housing", "everyday" or "saved"; None for income
    label: str  # the income category or payee, the spending category, or the savings institution
    amount: int  # the view's part of the payment, signed like the payment


def _classify(rows: Rows, start: date, end: date, shares: ViewShares) -> list[Tagged]:
    candidates, internal = rows.window(start, end)  # every household row, so pairs are found
    in_range = [t for t in candidates if start <= t.posted_on <= end and not t.excluded]
    saver_words = {name: name_words([name]) for name in sorted(set(rows.savers))}
    out: list[Tagged] = []
    for t, amount in weighted(in_range, shares):
        if t.id in internal:
            if t.amount_minor < 0:
                words = {w.upper() for w in _WORDS.findall(t.description)}
                for name, ws in saver_words.items():
                    if ws & words:
                        out.append(Tagged(t, "saved", "saved", name, amount))
                        break
            continue
        if t.amount_minor > 0:
            out.append(Tagged(t, "income", None, t.category or payee(t.description), amount))
        else:
            category = t.category or UNCATEGORISED
            group = "housing" if category in HOUSING else "everyday"
            out.append(Tagged(t, "spent", group, category, amount))
    return out


@dataclass
class Shape:
    """The flow of a period before it is drawn: sums by label, with the small ones folded."""

    sources: dict[str, int]
    destinations: dict[str, dict[str, int]]
    balance: int

    @property
    def total_in(self) -> int:
        return sum(self.sources.values())

    @property
    def totals(self) -> dict[str, int]:
        return {key: sum(items.values()) for key, items in self.destinations.items()}


@dataclass(frozen=True)
class Folding:
    """The labels a chart keeps on their own; anything else folds into the Other nodes."""

    sources: frozenset[str]
    groups: tuple[tuple[str, frozenset[str]], ...]

    @classmethod
    def of(cls, shape: Shape) -> Folding:
        return cls(
            frozenset(shape.sources) - {OTHER_SOURCES, DRAWN},
            tuple(
                (key, frozenset(items) - {FOLDED[key], LEFT})
                for key, items in shape.destinations.items()
            ),
        )


def _shape(tagged: list[Tagged], folding: Folding | None = None) -> Shape:
    income: dict[str, int] = {}
    spent: dict[str, dict[str, int]] = {"housing": {}, "everyday": {}}
    saved: dict[str, int] = {}
    for t in tagged:
        amount = abs(t.amount)
        if t.kind == "income":
            income[t.label] = income.get(t.label, 0) + amount
        elif t.kind == "saved":
            saved[t.label] = saved.get(t.label, 0) + amount
        else:
            group = spent[t.group or "everyday"]
            group[t.label] = group.get(t.label, 0) + amount
    balance = (
        sum(income.values()) - sum(sum(g.values()) for g in spent.values()) - sum(saved.values())
    )
    raw = {"housing": spent["housing"], "everyday": spent["everyday"], "saved": saved}
    if folding is None:
        sources = _top(income, MAX_SOURCES, OTHER_SOURCES)
        destinations = {key: _top(raw[key], MAX_PER_GROUP, FOLDED[key]) for key in raw}
    else:
        kept = dict(folding.groups)
        sources = _fold(income, folding.sources, OTHER_SOURCES)
        destinations = {key: _fold(raw[key], kept[key], FOLDED[key]) for key in raw}
    if balance < 0:
        sources[DRAWN] = -balance
    if balance > 0:
        destinations["saved"][LEFT] = balance
    return Shape(sources, destinations, balance)


def _matrix(
    sources: dict[str, int], totals: dict[str, int], keys: list[str]
) -> dict[str, list[int]]:
    """How much of each source goes to each group, in proportion to the groups' size. The largest
    source absorbs the few penny differences so every group receives exactly what it passes on."""
    matrix = {name: apportion(value, [totals[k] for k in keys]) for name, value in sources.items()}
    biggest = max(sources, key=lambda n: sources[n])
    for j, key in enumerate(keys):
        gap = totals[key] - sum(row[j] for row in matrix.values())
        matrix[biggest][j] = max(0, matrix[biggest][j] + gap)
    return matrix


def _node(node_id: str, label: str, column: int, group: str | None, value: int) -> dict:
    return {"id": node_id, "label": label, "column": column, "group": group, "value_minor": value}


def _link(source: str, target: str, value: int) -> dict:
    return {"source": source, "target": target, "value_minor": value}


def _live(shape: Shape) -> list[str]:
    totals = shape.totals
    return [key for key, _ in GROUPS if totals[key] > 0]


def _overview(shape: Shape) -> tuple[list[dict], list[dict]]:
    """Level 0: sources, the three groups and their destinations."""
    if shape.total_in == 0:
        return [], []
    totals = shape.totals
    live = _live(shape)
    names = dict(GROUPS)
    nodes = []
    links = []
    ordered = sorted(shape.sources.items(), key=lambda kv: (kv[0] == DRAWN, -kv[1], kv[0]))
    for label, value in ordered:
        nodes.append(_node(f"src:{label}", label, 0, None, value))
    for key in live:
        nodes.append(_node(f"grp:{key}", names[key], 1, key, totals[key]))
        for dest, value in shape.destinations[key].items():
            node_id = f"dst:{key}:{dest}"
            nodes.append(_node(node_id, dest, 2, key, value))
            links.append(_link(f"grp:{key}", node_id, value))
    # Each source feeds the groups in proportion to their size.
    matrix = _matrix(shape.sources, totals, live)
    for label, _ in ordered:
        for j, key in enumerate(live):
            if matrix[label][j] > 0:
                links.append(_link(f"src:{label}", f"grp:{key}", matrix[label][j]))
    return nodes, links


class _Period:
    """The payments of a period in one view, classified once, and (for a single month) the
    complete months before it that count towards the usual."""

    def __init__(
        self,
        s: Session,
        end: date,
        months: int,
        currency: str,
        view: str,
        with_history: bool = True,
    ):
        self.end, self.months, self.currency, self.view = end, months, currency, view
        self.shares = ViewShares(s, view)
        self.start = _month_start(end, months)
        self.history = usual_months(s, self.start, currency) if with_history and months == 1 else []
        self.rows = Rows(s, self.history[0] if self.history else self.start, end, currency)
        self.tagged = _classify(self.rows, self.start, end, self.shares)
        self.shape = _shape(self.tagged)
        self.nodes, self.links = _overview(self.shape)

    @property
    def wants_usual(self) -> bool:
        return self.months == 1

    def node(self, node_id: str) -> dict:
        found = next((n for n in self.nodes if n["id"] == node_id), None)
        if found is None:
            raise NotFound("no such node in this period")
        return found

    def past(self) -> Iterator[tuple[list[Tagged], Shape]]:
        """Each month that counts towards the usual, folded like this period."""
        folding = Folding.of(self.shape)
        for first in self.history:
            tagged = _classify(self.rows, first, month_end(first), self.shares)
            if any(t.amount for t in tagged):
                yield tagged, _shape(tagged, folding)

    def head(self) -> dict:
        return {
            "start": self.start,
            "end": self.end,
            "months": self.months,
            "currency": self.currency,
            "view": self.view,
        }


def _with_usual(nodes: list[dict], period: _Period, chart) -> None:
    """Set `usual_minor` on each node: None unless the period is a single month."""
    samples = []
    if period.wants_usual:
        samples = [chart(tagged, shape) for tagged, shape in period.past()]
    usual = usual_of(samples, [n["id"] for n in nodes])
    for n in nodes:
        n["usual_minor"] = usual[n["id"]]
        n["vs_usual_minor"] = vs_usual(n["value_minor"], usual[n["id"]])


def flow_report(
    s: Session, end: date, months: int, currency: str = "GBP", view: str = HOUSEHOLD
) -> dict:
    period = _Period(s, end, months, currency, view)
    nodes, links = period.nodes, period.links
    if nodes:
        _with_usual(
            nodes,
            period,
            lambda _tagged, shape: {n["id"]: n["value_minor"] for n in _overview(shape)[0]},
        )
    return {
        **period.head(),
        "total_in_minor": period.shape.total_in,
        "nodes": nodes,
        "links": links,
    }


DETAIL_LIMIT = 50
DETAIL_PARTS = 12
NOTES = {
    LEFT: (
        "What was left after spending and saving. It is not a payment, so there is nothing to list."
    ),
    DRAWN: (
        "More went out than came in during this period, so the difference came from balances "
        "already held. It is not a payment, so there is nothing to list."
    ),
}


def _belongs(node_id: str, shape: Shape, item: Tagged) -> bool:
    """Whether a payment is part of the node. Folded nodes take whatever the kept ones do not."""
    kind, _, rest = node_id.partition(":")
    if kind == "src":
        if item.kind != "income":
            return False
        kept = set(shape.sources) - {OTHER_SOURCES, DRAWN}
        return item.label not in kept if rest == OTHER_SOURCES else item.label == rest
    if kind == "grp":
        return item.group == rest
    group, _, label = rest.partition(":")
    if item.group != group or group not in FOLDED:
        return False
    folded = FOLDED[group]
    if label == folded:
        return item.label not in set(shape.destinations[group]) - {folded, LEFT}
    return item.label == label


def _grouped(rows: list[Tagged], key) -> list[tuple[str, int, int]]:
    sums: dict[str, list[int]] = {}
    for t in rows:
        entry = sums.setdefault(key(t), [0, 0])
        entry[0] += abs(t.amount)
        entry[1] += 1
    return [(k, v[0], v[1]) for k, v in sorted(sums.items(), key=lambda kv: (-kv[1][0], kv[0]))]


MAX_FOCUS_PAYEES = 8
OTHER_PAYEES = "Other payees"


def _payee_split(
    rows: list[Tagged], keep: frozenset[str] | None = None
) -> tuple[dict[str, int], dict[str, int]]:
    """(kept, folded) payee totals of a category: the biggest eight (or those in `keep`) and the
    rest."""
    sums = {name: value for name, value, _ in _grouped(rows, lambda t: payee(t.tx.description))}
    ordered = list(sums.items())  # biggest first
    if keep is None:
        kept = dict(ordered[:MAX_FOCUS_PAYEES]) if len(ordered) > MAX_FOCUS_PAYEES else sums
    else:
        kept = {k: v for k, v in ordered if k in keep}
    return kept, {k: v for k, v in ordered if k not in kept}


def flow_detail(
    s: Session,
    end: date,
    months: int,
    node_id: str,
    currency: str = "GBP",
    view: str = HOUSEHOLD,
    payee_name: str | None = None,
) -> dict:
    """What is behind one node of the flow: who was paid (or paid you), and the payments.

    `payee_name` keeps only the payments to (or from) that payee; for a category, "Other payees"
    keeps the payees its focus folds together. A payee with nothing here gives an empty list.
    """
    period = _Period(s, end, months, currency, view, with_history=False)
    node = period.node(node_id)
    shape = period.shape
    rows = [t for t in period.tagged if _belongs(node_id, shape, t)]
    if payee_name is not None:
        if node_id.startswith("dst:") and payee_name == OTHER_PAYEES:
            _, folded = _payee_split(rows)
            rows = [t for t in rows if payee(t.tx.description) in folded]
        else:
            rows = [t for t in rows if payee(t.tx.description) == payee_name]
    rows.sort(key=lambda t: (t.tx.posted_on, t.tx.id), reverse=True)
    names = {a.id: a.name for a in s.scalars(select(Account))}
    parts = []
    if node["column"] == 1:
        parts = [
            {"label": label, "value_minor": value}
            for label, value, _ in _grouped(rows, lambda t: t.label)[:DETAIL_PARTS]
        ]
    total = sum(abs(t.amount) for t in rows)
    if not rows and payee_name is None:
        total = node["value_minor"]  # a node with nothing to list, such as what was left
    return {
        "node": node,
        **period.head(),
        "payee": payee_name,
        "total_minor": total,
        "count": len(rows),
        "note": NOTES.get(node["label"], "") if payee_name is None else "",
        "parts": parts,
        "payees": [
            {"payee": name, "total_minor": value, "count": count}
            for name, value, count in _grouped(rows, lambda t: payee(t.tx.description))[
                :DETAIL_PARTS
            ]
        ],
        "transactions": [
            {
                "id": t.tx.id,
                "posted_on": t.tx.posted_on,
                "account_name": names.get(t.tx.account_id, ""),
                "description": t.tx.description,
                "payee": payee(t.tx.description),
                "category": t.tx.category,
                "amount_minor": t.tx.amount_minor,
                "share_minor": t.amount,  # the view's part of it; the whole amount for household
            }
            for t in rows[:DETAIL_LIMIT]
        ],
        "truncated": len(rows) > DETAIL_LIMIT,
    }


@dataclass
class _Focus:
    nodes: list[dict]
    links: list[dict]
    crumbs: list[dict]
    payees: frozenset[str] | None = None  # the payees kept on their own at a category


def _focus(
    tagged: list[Tagged], shape: Shape, node_id: str, payee_keep: frozenset[str] | None = None
) -> _Focus:
    """The part of the flow one node belongs to (see flow_focus). The node must exist."""
    totals = shape.totals
    live = _live(shape)
    names = dict(GROUPS)
    nodes: list[dict] = []
    links: list[dict] = []
    kind, _, rest = node_id.partition(":")
    if kind == "src":
        matrix = _matrix(shape.sources, totals, live)
        nodes.append(_node(node_id, rest, 0, None, shape.sources[rest]))
        for j, key in enumerate(live):
            flow = matrix[rest][j]
            if flow <= 0:
                continue
            nodes.append(_node(f"grp:{key}", names[key], 1, key, flow))
            links.append(_link(node_id, f"grp:{key}", flow))
            cats = shape.destinations[key]
            for label, value in zip(cats, apportion(flow, list(cats.values())), strict=True):
                if value > 0:
                    nodes.append(_node(f"dst:{key}:{label}", label, 2, key, value))
                    links.append(_link(f"grp:{key}", f"dst:{key}:{label}", value))
        crumbs = [{"id": node_id, "label": rest, "value_minor": shape.sources[rest]}]
        return _Focus(nodes, links, crumbs)

    if kind == "grp":
        key = rest
        matrix = _matrix(shape.sources, totals, live)
        j = live.index(key)
        for name in shape.sources:
            if matrix[name][j] > 0:
                nodes.append(_node(f"src:{name}", name, 0, None, matrix[name][j]))
                links.append(_link(f"src:{name}", node_id, matrix[name][j]))
        nodes.append(_node(node_id, names[key], 1, key, totals[key]))
        for cat, value in shape.destinations[key].items():
            nodes.append(_node(f"dst:{key}:{cat}", cat, 2, key, value))
            links.append(_link(node_id, f"dst:{key}:{cat}", value))
        crumbs = [{"id": node_id, "label": names[key], "value_minor": totals[key]}]
        return _Focus(nodes, links, crumbs)

    key, _, label = rest.partition(":")
    value = shape.destinations[key][label]
    group_id = f"grp:{key}"
    nodes.append(_node(group_id, names[key], 1, key, value))
    nodes.append(_node(node_id, label, 2, key, value))
    links.append(_link(group_id, node_id, value))
    rows = [t for t in tagged if _belongs(node_id, shape, t)]
    kept, folded = _payee_split(rows, payee_keep)
    for name, amount in kept.items():
        pid = f"pay:{key}:{label}:{name}"
        nodes.append(_node(pid, name, 3, key, amount))
        links.append(_link(node_id, pid, amount))
    if folded:
        pid = f"pay:{key}:{label}:{OTHER_PAYEES}"
        other = _node(pid, f"{OTHER_PAYEES} ({len(folded)})", 3, key, sum(folded.values()))
        other["folded"] = len(folded)
        nodes.append(other)
        links.append(_link(node_id, pid, other["value_minor"]))
    crumbs = [
        {"id": group_id, "label": names[key], "value_minor": totals[key]},
        {"id": node_id, "label": label, "value_minor": value},
    ]
    return _Focus(nodes, links, crumbs, frozenset(kept))


def flow_focus(
    s: Session, end: date, months: int, node_id: str, currency: str = "GBP", view: str = HOUSEHOLD
) -> dict:
    """The part of the flow that one node belongs to, redrawn on its own:

    - a source (`src:`): the groups and categories its money reached;
    - a group (`grp:`): the sources that fed it (their share of it) and its categories;
    - a category (`dst:`): its group (carrying only this category's value), the category and the
      payees it went to, the biggest eight on their own and the rest as "Other payees (N)".

    Scaled by proportion like the main chart, so each node still passes on exactly what it takes
    in. Columns keep their meaning: 0 sources, 1 groups, 2 categories, 3 payees.
    """
    period = _Period(s, end, months, currency, view)
    node = dict(period.node(node_id))
    focus = _focus(period.tagged, period.shape, node_id)

    def chart(tagged: list[Tagged], shape: Shape) -> dict[str, int]:
        if not any(n["id"] == node_id for n in _overview(shape)[0]):
            return {}  # the node had nothing that month: every part of it counts as 0
        past = _focus(tagged, shape, node_id, focus.payees)
        return {n["id"]: n["value_minor"] for n in past.nodes}

    _with_usual(focus.nodes, period, chart)
    node["usual_minor"] = next(n["usual_minor"] for n in focus.nodes if n["id"] == node_id)
    node["vs_usual_minor"] = vs_usual(node["value_minor"], node["usual_minor"])
    first = min(n["column"] for n in focus.nodes)
    return {
        "node": node,
        "breadcrumb": focus.crumbs,
        **period.head(),
        # What this chart starts from (its first column), and all the money in of the period.
        "total_in_minor": sum(n["value_minor"] for n in focus.nodes if n["column"] == first),
        "all_minor": period.shape.total_in,
        "nodes": focus.nodes,
        "links": focus.links,
    }
