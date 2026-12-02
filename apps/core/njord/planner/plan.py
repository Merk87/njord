"""Day-by-day cash plan for the current accounts, and the transfers that keep them funded.

Integer arithmetic only. Recurring items fall on their usual day of the month. The account that
receives the most regular income funds the others: it sends each one what it would be short, a
day before it first dips below its buffer, and is then checked itself.
"""

from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, timedelta

from njord.planner.detect import Item

ROUND_UP_TO = 1_000  # suggested transfers are rounded up to whole 10.00 units


@dataclass(frozen=True)
class AccountState:
    id: int
    name: str
    opening: int  # the latest known balance
    buffer: int  # the least the account should hold


@dataclass(frozen=True)
class Event:
    on: date
    label: str
    amount: int  # signed: money out is negative
    kind: str  # "item" or "transfer"


@dataclass
class AccountPlan:
    account: AccountState
    events: list[Event]
    lowest: int  # the lowest balance after the recommended transfers
    lowest_on: date | None
    first_breach: date | None  # when it would first drop under its buffer without help
    need: int  # how much more it needs to stay at its buffer, without help
    closing: int
    lowest_before: int = 0  # the lowest balance without any transfer
    # The balance at the end of each day of the plan, with and without the transfers.
    daily: list[tuple[date, int]] = field(default_factory=list)
    daily_before: list[tuple[date, int]] = field(default_factory=list)


@dataclass(frozen=True)
class Transfer:
    from_id: int
    to_id: int
    amount: int
    suggested: int
    by: date


@dataclass
class CashPlan:
    start: date
    end: date
    accounts: list[AccountPlan]
    transfers: list[Transfer]
    source_id: int | None
    shortfall: int  # what is missing in total even after the transfers
    income: int = 0
    outgoings: int = 0
    notes: list[str] = field(default_factory=list)


def occurrences(day: int, start: date, end: date) -> list[date]:
    """Dates between `start` and `end` (inclusive) that fall on `day` of a month."""
    out: list[date] = []
    year, month = start.year, start.month
    while date(year, month, 1) <= end:
        when = date(year, month, min(day, monthrange(year, month)[1]))
        if start <= when <= end:
            out.append(when)
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return out


def _daily(opening: int, events: list[Event], start: date, end: date) -> list[tuple[date, int]]:
    """The balance at the end of every day from `start` to `end`."""
    moved: dict[date, int] = {}
    for event in events:
        moved[event.on] = moved.get(event.on, 0) + event.amount
    out = []
    running, day = opening, start
    while day <= end:
        running += moved.get(day, 0)
        out.append((day, running))
        day += timedelta(days=1)
    return out


def _walk(account: AccountState, events: list[Event], today: date, end: date) -> AccountPlan:
    ordered = sorted(events, key=lambda e: (e.on, -e.amount))  # money in first on a shared day
    running = account.opening
    lowest, lowest_on = running, None
    first_breach = today + timedelta(days=1) if running < account.buffer else None
    for event in ordered:
        running += event.amount
        if running < lowest:
            lowest, lowest_on = running, event.on
        if running < account.buffer and first_breach is None:
            first_breach = event.on
    need = max(0, account.buffer - lowest)
    daily = _daily(account.opening, ordered, today + timedelta(days=1), end)
    return AccountPlan(
        account, ordered, lowest, lowest_on, first_breach, need, running, lowest, daily, daily
    )


def _round_up(amount: int) -> int:
    return -(-amount // ROUND_UP_TO) * ROUND_UP_TO


def build_plan(accounts: list[AccountState], items: list[Item], today: date, days: int) -> CashPlan:
    start, end = today + timedelta(days=1), today + timedelta(days=days)
    by_account: dict[int, list[Event]] = {a.id: [] for a in accounts}
    income: dict[int, int] = {a.id: 0 for a in accounts}
    for it in items:
        if it.account_id not in by_account:
            continue
        sign = 1 if it.direction == "in" else -1
        for when in occurrences(it.day, start, end):
            if (it.starts and when < it.starts) or (it.ends and when > it.ends):
                continue
            by_account[it.account_id].append(Event(when, it.label, sign * it.amount, "item"))
            if sign > 0:
                income[it.account_id] += it.amount
    plans = {a.id: _walk(a, by_account[a.id], today, end) for a in accounts}
    source_id = max(income, key=lambda k: income[k]) if any(income.values()) else None
    transfers: list[Transfer] = []
    if source_id is not None:
        for account in accounts:
            plan = plans[account.id]
            if account.id == source_id or plan.need == 0:
                continue
            breach = plan.first_breach or start
            by = max(start, breach - timedelta(days=1))
            suggested = _round_up(plan.need)
            transfers.append(Transfer(source_id, account.id, plan.need, suggested, by))
            by_account[account.id].append(Event(by, "Transfer in", plan.need, "transfer"))
            by_account[source_id].append(
                Event(by, f"Transfer to {account.name}", -plan.need, "transfer")
            )
        final = {a.id: _walk(a, by_account[a.id], today, end) for a in accounts}
        for account_id, after in final.items():  # keep what each account needed before help
            before = plans[account_id]
            after.need, after.first_breach = before.need, before.first_breach
            after.lowest_before = before.lowest
            after.daily_before = before.daily
        plans = final
    shortfall = 0
    if source_id is not None:
        source = plans[source_id]
        shortfall = max(0, source.account.buffer - source.lowest)
    else:
        shortfall = sum(p.need for p in plans.values())
    return CashPlan(
        start,
        end,
        list(plans.values()),
        sorted(transfers, key=lambda t: (t.by, t.to_id)),
        source_id,
        shortfall,
        sum(income.values()),
        sum(
            -e.amount for ev in by_account.values() for e in ev if e.kind == "item" and e.amount < 0
        ),
    )
