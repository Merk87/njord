"""Spending and income by month and category from imported transactions (excluded rows skipped)."""

import calendar
from collections import Counter
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from njord.models import Account, BankTransaction, HouseholdMember, Institution
from njord.money import div_half_even
from njord.reporting.internal import (
    OWN_TRANSFER,
    PAIR_WINDOW_DAYS,
    Row,
    internal_ids,
    name_words,
    sort_codes,
)
from njord.reporting.payees import payee, payee_key
from njord.reporting.views import ViewShares

UNCATEGORISED = "Uncategorised"
SAVING_TYPES = ("savings", "cash_isa", "stocks_isa", "investment")
TOP_PAYEES = 15
TOP_SOURCES = 8
MONTH_END_SLACK_DAYS = 3  # an account whose last entry is this close to month end is complete


def _month_start(end: date, months: int) -> date:
    index = end.year * 12 + end.month - 1 - (months - 1)
    return date(index // 12, index % 12 + 1, 1)


def _partial_months(s: Session, start: date, end: date, currency: str) -> list[str]:
    """Months in which a current account or card has no entries up to (nearly) the month's end.

    Statements come in by hand, so the newest months are often half there. Such a month is
    not a real total and must not drag the typical month down.
    """
    lasts = [
        last
        for last in s.scalars(
            select(func.max(BankTransaction.posted_on))
            .join(Account, Account.id == BankTransaction.account_id)
            .where(
                Account.status == "active",
                Account.type.in_(("current", "credit_card")),
                BankTransaction.currency == currency,
            )
            .group_by(BankTransaction.account_id)
        )
        if last is not None
    ]
    partial: list[str] = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        last_day = date(year, month, calendar.monthrange(year, month)[1])
        if any(last < last_day - timedelta(days=MONTH_END_SLACK_DAYS) for last in lasts):
            partial.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return partial


def _ranked(rows: list[tuple[str, int]], limit: int) -> list[dict]:
    """[(description, amount)] -> the biggest payees: name, total, how many payments."""
    totals: dict[str, int] = {}
    counts: Counter[str] = Counter()
    names: dict[str, Counter[str]] = {}
    for description, amount in rows:
        key = payee_key(description)
        totals[key] = totals.get(key, 0) + amount
        counts[key] += 1
        names.setdefault(key, Counter())[payee(description)] += 1
    order = sorted(totals, key=lambda k: (-totals[k], k))[:limit]
    return [
        {"payee": names[k].most_common(1)[0][0], "total_minor": totals[k], "count": counts[k]}
        for k in order
    ]


def _typical(complete: list[dict]) -> dict:
    """The average month over the months that are whole, and the share of income left over."""
    n = len(complete)
    income = sum(m["income_minor"] for m in complete)
    spending = sum(m["spending_minor"] for m in complete)
    return {
        "months": n,
        "income_minor": div_half_even(income, n) if n else 0,
        "spending_minor": div_half_even(spending, n) if n else 0,
        "net_minor": div_half_even(income - spending, n) if n else 0,
        "total_net_minor": income - spending,
        "saving_rate_bp": div_half_even((income - spending) * 10_000, income)
        if income > 0
        else None,
    }


def saver_institutions(s: Session) -> list[str]:
    """Institutions whose accounts here are all savings or investments."""
    types: dict[str, set[str]] = {}
    for name, kind in s.execute(
        select(Institution.name, Account.type).join(
            Account, Account.institution_id == Institution.id
        )
    ):
        types.setdefault(name, set()).add(kind)
    return sorted(name for name, kinds in types.items() if kinds <= set(SAVING_TYPES))


class Rows:
    """Every entry of a span (plus the pairing margin), fetched once, and the movements between
    the household's own accounts seen from any window inside it, exactly as `window_rows` would
    see them for that window alone."""

    def __init__(self, s: Session, first: date, last: date, currency: str):
        self.margin = timedelta(days=PAIR_WINDOW_DAYS)
        self.rows = (
            s.execute(
                select(BankTransaction).where(
                    BankTransaction.currency == currency,
                    BankTransaction.posted_on >= first - self.margin,
                    BankTransaction.posted_on <= last + self.margin,
                )
            )
            .scalars()
            .all()
        )
        # Paying a household member, or putting money into an institution that holds only the
        # household's savings or investments, is moving money, not spending it. Pension providers
        # and institutions that also hold a current account, card or mortgage are left out: they
        # sell other things too, and a payment to them may be a real expense.
        self.members = name_words(list(s.scalars(select(HouseholdMember.name))))
        self.savers = saver_institutions(s)
        self.institutions = name_words(self.savers)
        self.codes = sort_codes(list(s.scalars(select(Account.source_ref))))

    def window(self, start: date, end: date) -> tuple[list[BankTransaction], set[int]]:
        """The entries of the window plus the margin, and the ids that are movements.

        Pairing looks at every row, so leaving out one side of a transfer cannot turn the other
        side into income; callers drop the rows the owner left out afterwards.
        """
        candidates = [
            t for t in self.rows if start - self.margin <= t.posted_on <= end + self.margin
        ]
        internal = internal_ids(
            [
                Row(t.id, t.account_id, t.posted_on, t.amount_minor, t.currency, t.description)
                for t in candidates
            ],
            self.members,
            self.codes,
            self.institutions,
        )
        internal |= {t.id for t in candidates if t.category == OWN_TRANSFER}
        return candidates, internal


def window_rows(s: Session, start: date, end: date, currency: str):
    """Every entry in the window (plus the pairing margin) and the ids that are movements."""
    return Rows(s, start, end, currency).window(start, end)


def month_key(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def add_months(day: date, n: int) -> date:
    """The first day of the month `n` months after the month of `day`."""
    index = day.year * 12 + day.month - 1 + n
    return date(index // 12, index % 12 + 1, 1)


def month_end(day: date) -> date:
    return date(day.year, day.month, calendar.monthrange(day.year, day.month)[1])


def median(values: list[int]) -> int:
    """The middle value; for an even count the half-even mean of the middle two."""
    ordered = sorted(values)
    n = len(ordered)
    if n % 2:
        return ordered[n // 2]
    return div_half_even(ordered[n // 2 - 1] + ordered[n // 2], 2)


LATEST_LOOKBACK = 6


def latest_complete_month(s: Session, end: date, currency: str) -> date:
    """The first day of the newest month at or before `end` whose statements run to its end
    (looking back at most six months; the month of `end` itself when none does)."""
    month = date(end.year, end.month, 1)
    for back in range(LATEST_LOOKBACK):
        candidate = add_months(month, -back)
        if not _partial_months(s, candidate, month_end(candidate), currency):
            return candidate
    return month


USUAL_MONTHS = 6  # the usual of a month is the median of the six months before it
USUAL_MIN_MONTHS = 3  # with fewer months that hold any money, there is no usual


def usual_months(s: Session, month: date, currency: str) -> list[date]:
    """The first days of the complete months among the six before `month`, oldest first.
    Whether they hold any money (in the caller's view) is for the caller to check."""
    first = add_months(month, -USUAL_MONTHS)
    partial = set(_partial_months(s, first, month_end(add_months(month, -1)), currency))
    candidates = [add_months(first, i) for i in range(USUAL_MONTHS)]
    return [m for m in candidates if month_key(m) not in partial]


def usual_of(samples: list[dict[str, int]], keys) -> dict[str, int | None]:
    """The median of each key over the months sampled, a missing key counting as 0; None for
    every key when fewer than three months hold any money."""
    if len(samples) < USUAL_MIN_MONTHS:
        return {key: None for key in keys}
    return {key: median([sample.get(key, 0) for sample in samples]) for key in keys}


def weighted(rows: list[BankTransaction], shares: ViewShares | None) -> list[tuple]:
    """(row, the view's part of its amount) for the rows in the view. A row whose part is zero
    only because of the view (a member's share of a penny) is left out."""
    if shares is None or shares.is_household:
        return [(t, t.amount_minor) for t in rows]
    out = []
    for t in rows:
        part = shares.share(t.account_id, t.amount_minor)
        if part is None or (part == 0 and t.amount_minor != 0):
            continue
        out.append((t, part))
    return out


def _category_spending(
    rows: Rows, start: date, end: date, shares: ViewShares | None
) -> tuple[dict[str, int], bool]:
    """Spending by category in a window, and whether any money came in or went out in it."""
    candidates, internal = rows.window(start, end)
    in_range = [t for t in candidates if start <= t.posted_on <= end and not t.excluded]
    cats: dict[str, int] = {}
    any_money = False
    for t, amount in weighted([t for t in in_range if t.id not in internal], shares):
        if amount:
            any_money = True
        if amount < 0:
            name = t.category or UNCATEGORISED
            cats[name] = cats.get(name, 0) - amount
    return cats, any_money


def against_usual(
    s: Session, month: date, currency: str, shares: ViewShares | None, partial: bool
) -> dict:
    """Spending by category in one month next to its usual: the median of the complete months
    among the six before it that hold any money (None with fewer than three such months)."""
    history = usual_months(s, month, currency)
    rows = Rows(s, history[0] if history else month, month_end(month), currency)
    current, _ = _category_spending(rows, month, month_end(month), shares)
    samples = []
    for first in history:
        cats, any_money = _category_spending(rows, first, month_end(first), shares)
        if any_money:
            samples.append(cats)
    names = set(current) | {name for sample in samples for name in sample}
    usual = usual_of(samples, names)
    categories = [
        {"category": name, "spending_minor": current.get(name, 0), "usual_minor": usual[name]}
        for name in names
        if current.get(name, 0) > 0 or (usual[name] or 0) > 0
    ]
    categories.sort(key=lambda c: (-c["spending_minor"], -(c["usual_minor"] or 0), c["category"]))
    return {"month": month_key(month), "partial": partial, "categories": categories}


def spending_report(
    s: Session,
    end: date,
    months: int,
    currency: str = "GBP",
    view: str = "household",
    month: date | None = None,
) -> dict:
    """Income and spending by month and category. `view` counts a member's share of each
    payment (by the owner shares of its account) or only the joint accounts; `month` chooses the
    month of `against_usual` (by default the newest complete month at or before `end`)."""
    shares = ViewShares(s, view)
    start = _month_start(end, months)
    candidates, internal = window_rows(s, start, end, currency)
    in_range = [t for t in candidates if start <= t.posted_on <= end and not t.excluded]
    counted = weighted(in_range, shares)
    moved = [(t, a) for t, a in counted if t.id in internal]
    kept = [(t, a) for t, a in counted if t.id not in internal]
    rows = [(t.posted_on, a, t.category) for t, a in kept]
    other_currency = sum(
        1
        for account_id in s.scalars(
            select(BankTransaction.account_id).where(
                BankTransaction.excluded.is_(False),
                BankTransaction.currency != currency,
                BankTransaction.posted_on >= start,
                BankTransaction.posted_on <= end,
            )
        )
        if shares.includes(account_id)
    )
    per_month: dict[str, list[int]] = {}
    cats: dict[str, int] = {}
    for posted, amount, category in rows:
        key = f"{posted.year:04d}-{posted.month:02d}"
        bucket = per_month.setdefault(key, [0, 0])
        if amount >= 0:
            bucket[0] += amount
        else:
            bucket[1] += -amount
            name = category or UNCATEGORISED
            cats[name] = cats.get(name, 0) + -amount
    index = start.year * 12 + start.month - 1
    month_list = []
    for i in range(months):
        y, m = divmod(index + i, 12)
        key = f"{y:04d}-{m + 1:02d}"
        income, spending = per_month.get(key, [0, 0])
        month_list.append(
            {
                "month": key,
                "income_minor": income,
                "spending_minor": spending,
                "net_minor": income - spending,
            }
        )
    active = [m for m in month_list if m["income_minor"] or m["spending_minor"]]
    partial = _partial_months(s, start, end, currency)
    complete = [m for m in active if m["month"] not in partial] or active
    typical = _typical(complete)
    spent = [(t.description, -a) for t, a in kept if a < 0]
    earned = [(t.description, a) for t, a in kept if a > 0]
    income_cats: dict[str, int] = {}
    for t, amount in kept:
        if amount > 0:
            name = t.category or UNCATEGORISED
            income_cats[name] = income_cats.get(name, 0) + amount
    average = div_half_even(sum(m["spending_minor"] for m in active), len(active)) if active else 0
    if month is None:
        month = latest_complete_month(s, end, currency)
    chosen_partial = month_key(month) in set(_partial_months(s, month, month_end(month), currency))
    return {
        "currency": currency,
        "view": view,
        "start": start,
        "end": end,
        "months": month_list,
        "categories": [
            {"category": c, "spending_minor": v}
            for c, v in sorted(cats.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        "average_monthly_spending_minor": average,
        "months_with_data": len(active),
        "skipped_other_currency": other_currency,
        # Movements between your own accounts, left out of income and spending.
        "internal_count": len(moved),
        "internal_minor": sum(-a for _, a in moved if a < 0),
        "partial_months": partial,
        "typical": typical,
        "payees": [
            {"payee": p["payee"], "spending_minor": p["total_minor"], "count": p["count"]}
            for p in _ranked(spent, TOP_PAYEES)
        ],
        "sources": [
            {"payee": p["payee"], "income_minor": p["total_minor"], "count": p["count"]}
            for p in _ranked(earned, TOP_SOURCES)
        ],
        "income_categories": [
            {"category": c, "income_minor": v}
            for c, v in sorted(income_cats.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        "against_usual": against_usual(s, month, currency, shares, chosen_partial),
    }
