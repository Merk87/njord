"""The cash plan: recurring items from history, the owner's corrections, and the transfers."""

from dataclasses import dataclass, replace
from datetime import date, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from njord.accounts.service import AccountError
from njord.flows.service import all_flows
from njord.ledger.snapshots import NotFound, balance_as_of, fx_rate_as_of
from njord.models import (
    Account,
    BalanceSnapshot,
    BankTransaction,
    HouseholdMember,
    PlannerBuffer,
    PlannerItem,
)
from njord.money import convert, format_rate, median
from njord.planner.detect import Item, Tx, detect
from njord.planner.plan import AccountState, CashPlan, build_plan
from njord.reporting.internal import OWN_TRANSFER, name_words

DEFAULT_BUFFER = 20_000  # 200.00 until the owner sets one
STALE_DAYS = 7
FLOW_MATCH_PERCENT = 15  # a manual flow this close to a detected item replaces it
MIN_CARD_MATCHES = 2


@dataclass
class Entry:
    item: Item
    source: str  # "history", "flow" or "card"
    detected_amount: int
    detected_label: str = ""
    ignored: bool = False
    overridden: bool = False


def _current_accounts(s: Session) -> list[Account]:
    return list(
        s.scalars(
            select(Account)
            .where(Account.type == "current", Account.status == "active")
            .order_by(Account.id)
        )
    )


def set_buffer(s: Session, account_id: int, buffer_minor: int) -> None:
    account = s.get(Account, account_id)
    if account is None:
        raise NotFound("no such account")
    if buffer_minor < 0:
        raise AccountError("a buffer cannot be negative")
    row = s.get(PlannerBuffer, account_id)
    if row is None:
        s.add(PlannerBuffer(account_id=account_id, buffer_minor=buffer_minor))
    else:
        row.buffer_minor = buffer_minor


def set_item(
    s: Session,
    account_id: int,
    key: str,
    ignored: bool | None,
    amount_minor: int | None,
    day: int | None,
    clear_amount: bool,
    label: str | None = None,
) -> None:
    if s.get(Account, account_id) is None:
        raise NotFound("no such account")
    if amount_minor is not None and amount_minor <= 0:
        raise AccountError("an amount must be greater than zero")
    if day is not None and not 1 <= day <= 31:
        raise AccountError("the day must be between 1 and 31")
    row = s.scalar(
        select(PlannerItem).where(PlannerItem.account_id == account_id, PlannerItem.key == key)
    )
    if row is None:
        row = PlannerItem(account_id=account_id, key=key, ignored=False)
        s.add(row)
    if ignored is not None:
        row.ignored = ignored
    if clear_amount:
        row.amount_minor = None
    elif amount_minor is not None:
        row.amount_minor = amount_minor
    if day is not None:
        row.day = day
    if label is not None:
        row.label = label.strip() or None  # a blank name goes back to the detected one


def _card_items(s: Session, current_ids: set[int], txs: list[Tx]) -> list[Item]:
    """A card bill paid from a current account. Each payment equals a statement balance exactly."""
    out: list[Item] = []
    for card in s.scalars(select(Account).where(Account.type == "credit_card")):
        bills = list(
            s.scalars(
                select(BalanceSnapshot)
                .where(BalanceSnapshot.account_id == card.id, BalanceSnapshot.source == "manual")
                .order_by(BalanceSnapshot.as_of)
            )
        )
        amounts = {b.amount_minor for b in bills if b.amount_minor > 0}
        if len(bills) < MIN_CARD_MATCHES:
            continue
        matches: dict[int, list[Tx]] = {}
        for tx in txs:
            if tx.account_id in current_ids and tx.amount < 0 and -tx.amount in amounts:
                matches.setdefault(tx.account_id, []).append(tx)
        if not matches:
            continue
        payer, paid = max(matches.items(), key=lambda kv: len(kv[1]))
        if len(paid) < MIN_CARD_MATCHES:
            continue
        recent = [b.amount_minor for b in bills if b.amount_minor > 0][-3:]  # bills that were due
        out.append(
            Item(
                payer,
                f"CARD {card.id}",
                "out",
                f"{card.name} bill",
                median(recent),
                median(t.on.day for t in paid),
                len(paid),
                max(t.on for t in paid),
                True,
            )
        )
    return out


def _flow_items(
    s: Session, current_ids: set[int], as_of: date, currency: str
) -> list[tuple[Item, str]]:
    out = []
    for flow in all_flows(s):
        if (
            flow.account_id not in current_ids
            or flow.frequency != "monthly"
            or flow.currency != currency
        ):
            continue
        if flow.end_date is not None and flow.end_date < as_of:
            continue
        out.append(
            (
                Item(
                    flow.account_id,
                    f"FLOW {flow.id}",
                    flow.direction,
                    flow.name,
                    flow.amount_minor,
                    flow.day,
                    1,
                    as_of,
                    False,
                    flow.start_date if flow.start_date > as_of else None,
                    flow.end_date,
                ),
                "flow",
            )
        )
    return out


def _entries(s: Session, as_of: date, accounts: list[Account], currency: str) -> list[Entry]:
    current_ids = {a.id for a in accounts}
    txs = [
        Tx(t.account_id, t.posted_on, t.amount_minor, t.description)
        for t in s.scalars(
            select(BankTransaction).where(
                BankTransaction.account_id.in_(current_ids),
                # "Counts" only decides what the reports show: the money still left the account,
                # so the plan sees it. Own transfers are out: the plan makes those itself.
                or_(BankTransaction.category.is_(None), BankTransaction.category != OWN_TRANSFER),
            )
        )
    ]
    members = name_words(list(s.scalars(select(HouseholdMember.name))))
    detected = detect(txs, as_of, members)
    flows = _flow_items(s, current_ids, as_of, currency)
    entries: list[Entry] = []
    for item in detected:
        similar = [
            f
            for f, _ in flows
            if f.account_id == item.account_id
            and f.direction == item.direction
            and abs(f.amount - item.amount) * 100 <= FLOW_MATCH_PERCENT * item.amount
        ]
        if any(f.starts is None for f in similar):
            continue  # a flow already in force stands for it
        if similar:  # one that starts later replaces it from that day: the payment stops then
            item = replace(item, ends=min(f.starts for f in similar) - timedelta(days=1))
        entries.append(Entry(item, "history", item.amount, item.label))
    entries += [Entry(item, source, item.amount, item.label) for item, source in flows]
    entries += [
        Entry(item, "card", item.amount, item.label) for item in _card_items(s, current_ids, txs)
    ]
    corrections = {
        (c.account_id, c.key): c
        for c in s.scalars(select(PlannerItem))
        if c.account_id in current_ids
    }
    for entry in entries:
        fix = corrections.get((entry.item.account_id, entry.item.key))
        if fix is None:
            continue
        entry.ignored = fix.ignored
        amount = fix.amount_minor if fix.amount_minor is not None else entry.item.amount
        day = fix.day if fix.day is not None else entry.item.day
        entry.overridden = amount != entry.item.amount or day != entry.item.day
        entry.item = replace(
            entry.item, label=fix.label or entry.item.label, amount=amount, day=day
        )
    return entries


def _serialise(
    plan: CashPlan, entries: list[Entry], notes: list[str], names: dict[int, str]
) -> dict:
    return {
        "as_of": plan.start - timedelta(days=1),
        "start": plan.start,
        "end": plan.end,
        "source_account_id": plan.source_id,
        "shortfall_minor": plan.shortfall,
        "income_minor": plan.income,
        "outgoings_minor": plan.outgoings,
        "notes": notes,
        "transfers": [
            {
                "from_account_id": t.from_id,
                "from_name": names[t.from_id],
                "to_account_id": t.to_id,
                "to_name": names[t.to_id],
                "amount_minor": t.amount,
                "suggested_minor": t.suggested,
                "by": t.by,
            }
            for t in plan.transfers
        ],
        "accounts": [
            {
                "account_id": p.account.id,
                "name": p.account.name,
                "opening_minor": p.account.opening,
                "buffer_minor": p.account.buffer,
                "lowest_minor": p.lowest,
                "lowest_before_minor": p.lowest_before,
                "lowest_on": p.lowest_on,
                "need_minor": p.need,
                "first_breach": p.first_breach,
                "closing_minor": p.closing,
                "daily": [{"on": on, "balance_minor": b} for on, b in p.daily],
                "daily_before": [{"on": on, "balance_minor": b} for on, b in p.daily_before],
                "events": [
                    {"on": e.on, "label": e.label, "amount_minor": e.amount, "kind": e.kind}
                    for e in p.events
                ],
            }
            for p in plan.accounts
        ],
        "items": [
            {
                "account_id": e.item.account_id,
                "key": e.item.key,
                "direction": e.item.direction,
                "label": e.item.label,
                "detected_label": e.detected_label,
                "amount_minor": e.item.amount,
                "detected_amount_minor": e.detected_amount,
                "day": e.item.day,
                "months": e.item.months,
                "variable": e.item.variable,
                "source": e.source,
                "ignored": e.ignored,
                "overridden": e.overridden,
            }
            for e in entries
        ],
    }


def build(s: Session, as_of: date, days: int, currency: str = "GBP") -> dict:
    """The cash plan in `currency` (the general currency): accounts in it plan their payments;
    accounts in another currency add their balance, converted at the rate of the day."""
    everything = _current_accounts(s)
    home = [a for a in everything if a.currency == currency]
    buffers = {b.account_id: b.buffer_minor for b in s.scalars(select(PlannerBuffer))}
    notes: list[str] = []
    states: list[AccountState] = []
    openings: dict[int, date | None] = {}
    conversion: dict[int, tuple[int, str, date]] = {}  # native balance, rate text, rate date
    # Payments are read from the accounts in the plan's currency; another only adds its balance.
    entries = _entries(s, as_of, home, currency)
    pays_something = {
        e.item.account_id for e in entries if e.item.direction == "out" and not e.ignored
    }
    accounts: list[Account] = []
    for a in everything:
        point = balance_as_of(s, a.id, as_of)
        opening = point.amount_minor if point else 0
        if a.currency != currency:
            rate = fx_rate_as_of(s, a.currency, currency, as_of)
            if rate is None:
                notes.append(
                    f"{a.name} is in {a.currency} and there is no {a.currency}/{currency} "
                    "rate yet, so it is left out of the plan."
                )
                continue
            conversion[a.id] = (opening, format_rate(rate.rate_scaled), rate.as_of)
            opening = convert(opening, a.currency, currency, rate.rate_scaled)
        accounts.append(a)
        openings[a.id] = point.as_of if point else None
        if point is None:
            notes.append(f"{a.name} has no balance yet, so the plan starts it at zero.")
        elif (as_of - point.as_of).days > STALE_DAYS:
            notes.append(
                f"{a.name}: the latest balance is from {point.as_of.isoformat()}, so payments "
                "made since are not in it."
            )
        states.append(
            AccountState(
                a.id,
                a.name,
                opening,
                # An account that never pays anything (a staging account) needs no cushion.
                buffers.get(a.id, DEFAULT_BUFFER if a.id in pays_something else 0),
            )
        )
    # Payments are planned in one currency; moving money across currencies is not suggested.
    others = {a.id for a in accounts if a.currency != currency}
    for flow in all_flows(s):
        if flow.account_id in others and (flow.end_date is None or flow.end_date >= as_of):
            notes.append(
                f"'{flow.name}' is in {flow.currency}: the plan only adds that account's "
                f"balance, and plans payments in {currency}."
            )
    plan = build_plan(states, [e.item for e in entries if not e.ignored], as_of, days)
    result = _serialise(plan, entries, notes, {a.id: a.name for a in accounts})
    result["currency"] = currency
    currencies = {a.id: a.currency for a in accounts}
    for row in result["accounts"]:
        account_id = row["account_id"]
        row["opening_as_of"] = openings[account_id]
        row["currency"] = currencies[account_id]
        native, rate_text, rate_day = conversion.get(account_id, (None, None, None))
        row["native_opening_minor"] = native
        row["fx_rate"] = rate_text
        row["fx_as_of"] = rate_day
    return result
