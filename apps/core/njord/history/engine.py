"""Estimated balance history between a known earlier value and a real later one.

Integer arithmetic only. These points are estimates: callers store them flagged as such and
never let them override a real balance.
"""

from calendar import monthrange
from datetime import date, timedelta

from njord.money import div_half_even


def _last_day(year: int, month: int) -> date:
    return date(year, month, monthrange(year, month)[1])


def month_ends_between(start: date, end: date) -> list[date]:
    """Month ends strictly after `start` and strictly before `end`."""
    out: list[date] = []
    year, month = start.year, start.month
    while True:
        last = _last_day(year, month)
        if last >= end:
            break
        if last > start:
            out.append(last)
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return out


def interpolate_linear(
    start_on: date, start_amount: int, end_on: date, end_amount: int, dates: list[date]
) -> list[tuple[date, int]]:
    """A straight line between two balances, rounded half-even to the minor unit."""
    span = (end_on - start_on).days
    if span <= 0:
        raise ValueError("the later balance must be after the earlier one")
    return [
        (d, start_amount + div_half_even((end_amount - start_amount) * (d - start_on).days, span))
        for d in dates
    ]


def monthly_deposits(first: date, day: int, amount: int, until: date) -> list[tuple[date, int]]:
    """One deposit a month on `day` (clamped to short months), from `first` up to `until`."""
    out: list[tuple[date, int]] = []
    year, month = first.year, first.month
    while True:
        when = date(year, month, min(day, monthrange(year, month)[1]))
        if when > until:
            return out
        if when >= first:
            out.append((when, amount))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)


def interpolate_deposits(
    start_on: date,
    start_amount: int,
    deposits: list[tuple[date, int]],
    end_on: date,
    end_amount: int,
    dates: list[date],
) -> list[tuple[date, int]]:
    """Known deposits as they happened, and the interest earned spread by balance-days.

    Principal is the opening amount plus the deposits made so far. Whatever the real closing
    balance holds beyond all principal is interest; it is spread in proportion to principal times
    days, so it builds as money accumulates instead of rising in a straight line.
    """
    if end_on <= start_on:
        raise ValueError("the later balance must be after the earlier one")
    events = sorted((d, a) for d, a in deposits if start_on <= d <= end_on)

    def principal(on: date) -> int:
        return start_amount + sum(a for d, a in events if d <= on)

    interest = end_amount - principal(end_on)
    wanted = sorted(set(dates) | {end_on})
    weight_at: dict[date, int] = {}
    weight = 0
    day = start_on
    cursor = 0
    while day < end_on:
        weight += principal(day)  # earns over (day, day + 1] on the balance at the end of `day`
        day += timedelta(days=1)
        if cursor < len(wanted) and wanted[cursor] == day:
            weight_at[day] = weight
            cursor += 1
    total = weight_at[end_on]
    if total <= 0 and interest != 0:
        raise ValueError("there is interest to spread but no money earning it")
    out: list[tuple[date, int]] = []
    for d in dates:
        share = div_half_even(interest * weight_at[d], total) if total > 0 else 0
        out.append((d, principal(d) + share))
    return out
