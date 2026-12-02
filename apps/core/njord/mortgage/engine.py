"""Mortgage projection: integer arithmetic, daily or monthly interest, overpayments, drift.

Pure functions, no database. Rates are annual parts per million (3.95% = 39 500). Three bases:
`daily` accrues on the actual number of days over 365 and charges on the payment date; `monthly`
charges one twelfth of the annual rate on the payment date; `month_end` accrues daily like
`daily` but capitalises on the last day of each month (Lloyds' convention, verified against a
real 12-month history), so the balance shown mid-month excludes interest not yet charged.
Each charge has one half-even rounding. The latest balance the owner enters is the anchor.
"""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta

from njord.money import MAX_MINOR, PPM, div_half_even

DAYS_IN_YEAR = 365
MAX_PAYMENT_DAY = 28
BASES = ("daily", "monthly", "month_end")


@dataclass(frozen=True)
class Term:
    effective_from: date
    annual_rate_ppm: int
    payment_minor: int


@dataclass(frozen=True)
class Overpayment:
    on: date
    amount_minor: int


@dataclass(frozen=True)
class Row:
    start: date
    end: date
    opening: int
    interest: int
    payment: int
    overpayment: int
    principal: int
    closing: int


@dataclass(frozen=True)
class Projection:
    rows: list[Row]
    repaid_on: date | None
    never_repaid: bool
    total_interest: int
    warnings: list[str]


@dataclass(frozen=True)
class Drift:
    from_date: date
    to_date: date
    expected: int
    actual: int
    difference: int


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    index = year * 12 + (month - 1) + delta
    return index // 12, index % 12 + 1


def _payment_date(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, monthrange(year, month)[1]))


def next_payment_date(after: date, payment_day: int) -> date:
    """First payment date strictly after `after`."""
    if not 1 <= payment_day <= MAX_PAYMENT_DAY:
        raise ValueError(f"payment day must be between 1 and {MAX_PAYMENT_DAY}")
    candidate = _payment_date(after.year, after.month, payment_day)
    if candidate > after:
        return candidate
    year, month = _shift_month(after.year, after.month, 1)
    return _payment_date(year, month, payment_day)


def _term_at(terms: list[Term], on: date) -> Term:
    chosen = terms[0]
    for term in terms:
        if term.effective_from <= on:
            chosen = term
    return chosen


def _sorted_terms(terms: list[Term]) -> list[Term]:
    if not terms:
        raise ValueError("no interest rate has been entered for this mortgage")
    return sorted(terms, key=lambda t: t.effective_from)


def _accrue(
    start: date,
    end: date,
    balance: int,
    terms: list[Term],
    overpayments: list[Overpayment],
    basis: str,
) -> tuple[int, int, int]:
    """Interest charged for (start, end], balance after overpayments, overpayments applied."""
    in_window = [o for o in overpayments if start < o.on <= end]
    overpaid = 0
    if basis == "monthly":
        opening = balance
        for o in in_window:
            applied = min(o.amount_minor, balance)
            balance -= applied
            overpaid += applied
        rate = _term_at(terms, end).annual_rate_ppm
        return div_half_even(opening * rate, 12 * PPM), balance, overpaid
    cuts = {start, end}
    cuts.update(o.on for o in in_window if o.on < end)
    cuts.update(t.effective_from for t in terms if start < t.effective_from < end)
    ordered = sorted(cuts)
    numerator = 0
    for a, b in zip(ordered, ordered[1:], strict=False):
        for o in in_window:
            if o.on == a:
                applied = min(o.amount_minor, balance)
                balance -= applied
                overpaid += applied
        numerator += balance * _term_at(terms, a).annual_rate_ppm * (b - a).days
    for o in in_window:
        if o.on == end:
            applied = min(o.amount_minor, balance)
            balance -= applied
            overpaid += applied
    return div_half_even(numerator, DAYS_IN_YEAR * PPM), balance, overpaid


def _last_day(on: date) -> date:
    return date(on.year, on.month, monthrange(on.year, on.month)[1])


def _month_end_row(
    start: date,
    balance: int,
    payment_day: int,
    terms: list[Term],
    overpayments: list[Overpayment],
) -> Row:
    """One calendar month from `start` (an anchor or a month end) to the next month end.

    Interest accrues from the previous month end. For a part month the balance at that month end
    is rebuilt by adding back what the anchor already reflects (the payment and any overpayments
    made since), so the month's interest is complete.
    """
    end = _last_day(start) if start < _last_day(start) else _last_day(start + timedelta(days=1))
    base = date(end.year, end.month, 1) - timedelta(days=1)  # the previous month end
    pay_on = _payment_date(end.year, end.month, payment_day)
    payment_plan = _term_at(terms, pay_on).payment_minor
    over_before = sum(o.amount_minor for o in overpayments if base < o.on <= start)
    paid_before = payment_plan if base < pay_on <= start else 0
    running = balance + over_before + paid_before
    events = [(o.on, 0, o.amount_minor) for o in overpayments if base < o.on <= end]
    if base < pay_on <= end:
        events.append((pay_on, 1, payment_plan))
    cuts = {base, end, *(e[0] for e in events)}
    cuts.update(t.effective_from for t in terms if base < t.effective_from < end)
    ordered = sorted(cuts)
    numerator, paid, overpaid = 0, 0, 0
    for a, b in zip(ordered, ordered[1:], strict=False):
        for when, kind, amount in sorted(e for e in events if e[0] == a):
            applied = min(amount, running)
            running -= applied
            if when > start:  # amounts at or before the anchor are already in its balance
                if kind:
                    paid += applied
                else:
                    overpaid += applied
        numerator += running * _term_at(terms, a).annual_rate_ppm * (b - a).days
    for when, kind, amount in sorted(e for e in events if e[0] == end):
        applied = min(amount, running)
        running -= applied
        if when > start:
            if kind:
                paid += applied
            else:
                overpaid += applied
    interest = div_half_even(numerator, DAYS_IN_YEAR * PPM)
    closing = running + interest
    return Row(start, end, balance, interest, paid, overpaid, paid - interest + overpaid, closing)


def _project_month_end(
    anchor_date: date,
    anchor_balance: int,
    payment_day: int,
    terms: list[Term],
    overpayments: list[Overpayment],
    max_months: int,
) -> Projection:
    rows: list[Row] = []
    warnings: list[str] = []
    balance = max(anchor_balance, 0)
    start = anchor_date
    total_interest = 0
    repaid_on: date | None = None if balance > 0 else anchor_date
    while balance > 0 and len(rows) < max_months:
        row = _month_end_row(start, balance, payment_day, terms, overpayments)
        # Only a whole month says anything: a part month starts after a payment the anchor
        # already reflects, while its interest covers the full month.
        whole_month = row.start == _last_day(row.start)
        if (
            whole_month
            and row.payment < row.interest
            and not any("does not cover" in w for w in warnings)
        ):
            warnings.append(
                f"The monthly payment does not cover the interest from {row.end.isoformat()}"
            )
        if row.closing > MAX_MINOR:
            warnings.append("The balance grows beyond any sensible amount; the projection stops")
            break
        rows.append(row)
        total_interest += row.interest
        balance, start = row.closing, row.end
        if balance == 0:
            repaid_on = row.end
    never = balance > 0
    if never:
        warnings.append("The mortgage is not repaid within the projected period")
    return Projection(rows, repaid_on, never, total_interest, warnings)


def _balance_on_month_end(
    anchor_date: date,
    anchor_balance: int,
    payment_day: int,
    terms: list[Term],
    overpayments: list[Overpayment],
    on: date,
) -> int:
    """Balance on `on`: the last month end's balance less payments since; interest not yet
    charged is excluded, which is what the bank shows."""
    months = (on.year - anchor_date.year) * 12 + on.month - anchor_date.month + 2
    rows = _project_month_end(
        anchor_date, anchor_balance, payment_day, terms, overpayments, months
    ).rows
    balance, start = max(anchor_balance, 0), anchor_date
    for row in rows:
        if row.end > on:
            break
        balance, start = row.closing, row.end
    pay_on = _payment_date(on.year, on.month, payment_day)
    if start < pay_on <= on:
        balance -= min(_term_at(terms, pay_on).payment_minor, balance)
    for o in overpayments:
        if start < o.on <= on:
            balance -= min(o.amount_minor, balance)
    return balance


def project(
    anchor_date: date,
    anchor_balance: int,
    payment_day: int,
    terms: list[Term],
    overpayments: list[Overpayment],
    basis: str = "daily",
    max_months: int = 600,
) -> Projection:
    terms = _sorted_terms(terms)
    if basis == "month_end":
        return _project_month_end(
            anchor_date, anchor_balance, payment_day, terms, overpayments, max_months
        )
    rows: list[Row] = []
    warnings: list[str] = []
    balance = max(anchor_balance, 0)
    start = anchor_date
    total_interest = 0
    repaid_on: date | None = None if balance > 0 else anchor_date
    while balance > 0 and len(rows) < max_months:
        end = next_payment_date(start, payment_day)
        interest, after_over, overpaid = _accrue(start, end, balance, terms, overpayments, basis)
        owed = after_over + interest
        payment = min(_term_at(terms, end).payment_minor, owed)
        if payment < interest and not any("does not cover" in w for w in warnings):
            warnings.append(
                f"The monthly payment does not cover the interest from {end.isoformat()}"
            )
        closing = owed - payment
        if closing > MAX_MINOR:
            warnings.append("The balance grows beyond any sensible amount; the projection stops")
            break
        rows.append(
            Row(
                start,
                end,
                balance,
                interest,
                payment,
                overpaid,
                payment - interest + overpaid,
                closing,
            )
        )
        total_interest += interest
        balance, start = closing, end
        if balance == 0:
            repaid_on = end
    never = balance > 0
    if never:
        warnings.append("The mortgage is not repaid within the projected period")
    return Projection(rows, repaid_on, never, total_interest, warnings)


def balance_on(
    anchor_date: date,
    anchor_balance: int,
    payment_day: int,
    terms: list[Term],
    overpayments: list[Overpayment],
    on: date,
    basis: str = "daily",
) -> int:
    """Projected balance owed on `on` (interest accrued, not yet charged, is included)."""
    if on < anchor_date:
        raise ValueError("the date is before the anchor balance")
    terms = _sorted_terms(terms)
    if basis == "month_end":
        return _balance_on_month_end(
            anchor_date, anchor_balance, payment_day, terms, overpayments, on
        )
    months = (on.year - anchor_date.year) * 12 + on.month - anchor_date.month + 2
    projection = project(
        anchor_date, anchor_balance, payment_day, terms, overpayments, basis, months
    )
    balance, start = max(anchor_balance, 0), anchor_date
    for row in projection.rows:
        if row.end > on:
            break
        balance, start = row.closing, row.end
    if start == on or balance == 0:
        return balance
    if basis == "monthly":
        # One month's interest is charged on the payment date; a part month accrues pro rata.
        end = next_payment_date(start, payment_day)
        full, _, _ = _accrue(
            start, end, balance, terms, [o for o in overpayments if o.on <= on], basis
        )
        _, after_over, _ = _accrue(start, on, balance, terms, overpayments, basis)
        return after_over + div_half_even(full * (on - start).days, (end - start).days)
    interest, after_over, _ = _accrue(start, on, balance, terms, overpayments, basis)
    return after_over + interest


def drift(
    points: list[tuple[date, int]],
    payment_day: int,
    terms: list[Term],
    overpayments: list[Overpayment],
    basis: str = "daily",
) -> list[Drift]:
    """For each pair of consecutive entered balances: projected balance versus the entered one."""
    ordered = sorted(points)
    result: list[Drift] = []
    for (d1, b1), (d2, b2) in zip(ordered, ordered[1:], strict=False):
        expected = balance_on(d1, b1, payment_day, terms, overpayments, d2, basis)
        result.append(Drift(d1, d2, expected, b2, b2 - expected))
    return result


def months_between(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + end.month - start.month
