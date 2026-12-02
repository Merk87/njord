"""Rebuild estimated balance history for an account from a few known facts.

The owner supplies an earlier value (and, where known, deposits); the real later balance already
in the database is the end point. Everything in between is stored as an estimate that a real
balance always replaces, and re-running replaces the estimates and nothing else.
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from njord.history.engine import (
    interpolate_deposits,
    interpolate_linear,
    month_ends_between,
    monthly_deposits,
)
from njord.ledger.snapshots import ESTIMATE_SOURCE, SnapshotConflict, add_snapshot
from njord.models import Account, BalanceSnapshot, BankTransaction, Mortgage
from njord.money import AmountError, div_half_even, parse_amount
from njord.mortgage.engine import Overpayment, Term, balance_on
from njord.mortgage.service import build_view

METHODS = ("linear", "deposits", "mortgage", "card", "balances")
MANUAL = "manual"


class BackfillError(ValueError):
    """The recipe is wrong or contradicts a real balance; nothing is changed."""


@dataclass(frozen=True)
class BackfillResult:
    points: int
    note: str = ""


def _date(text: object, label: str) -> date:
    try:
        return date.fromisoformat(str(text))
    except ValueError:
        raise BackfillError(f"{label}: not a date (use YYYY-MM-DD)") from None


def _amount(text: object, account: Account, label: str) -> int:
    try:
        return parse_amount(str(text), account.currency)
    except AmountError as exc:
        raise BackfillError(f"{label}: {exc}") from None


def _given(s: Session, account: Account, on: date, amount: int) -> None:
    """Store a value the owner supplied, as a real balance."""
    try:
        add_snapshot(s, account.id, on, amount, MANUAL)
    except SnapshotConflict as exc:
        raise BackfillError(str(exc)) from None


def _clear_estimates(s: Session, account: Account) -> None:
    s.execute(
        delete(BalanceSnapshot).where(
            BalanceSnapshot.account_id == account.id, BalanceSnapshot.source == ESTIMATE_SOURCE
        )
    )
    s.flush()


def _later_real(s: Session, account: Account, after: date) -> BalanceSnapshot:
    snap = s.scalar(
        select(BalanceSnapshot)
        .where(
            BalanceSnapshot.account_id == account.id,
            BalanceSnapshot.as_of > after,
            BalanceSnapshot.source != ESTIMATE_SOURCE,
        )
        .order_by(BalanceSnapshot.as_of, BalanceSnapshot.id)
        .limit(1)
    )
    if snap is None:
        raise BackfillError("there is no later real balance to estimate towards")
    return snap


def _store(s: Session, account: Account, points: list[tuple[date, int]]) -> int:
    for on, amount in points:
        add_snapshot(s, account.id, on, amount, ESTIMATE_SOURCE)
    return len(points)


def _opening(spec: dict, account: Account) -> tuple[date, int]:
    opening = spec.get("opening")
    if not isinstance(opening, dict):
        raise BackfillError("this method needs an 'opening' with a date and an amount")
    return _date(opening.get("on"), "opening date"), _amount(
        opening.get("amount"), account, "opening"
    )


def _deposits(spec: dict, account: Account, until: date) -> list[tuple[date, int]]:
    found: list[tuple[date, int]] = []
    for item in spec.get("deposits", []):
        found.append(
            (_date(item.get("on"), "deposit date"), _amount(item.get("amount"), account, "deposit"))
        )
    monthly = spec.get("monthly")
    if monthly:
        day = monthly.get("day")
        if not isinstance(day, int) or not 1 <= day <= 31:
            raise BackfillError("monthly deposits need a day between 1 and 31")
        found += monthly_deposits(
            _date(monthly.get("from"), "monthly start"),
            day,
            _amount(monthly.get("amount"), account, "monthly deposit"),
            until,
        )
    return sorted(found)


def _interpolate(s: Session, account: Account, spec: dict, with_deposits: bool) -> BackfillResult:
    start_on, start_amount = _opening(spec, account)
    _given(s, account, start_on, start_amount)
    if spec.get("opens_account"):
        account.opened_on = start_on
    end = _later_real(s, account, start_on)
    _clear_estimates(s, account)
    dates = month_ends_between(start_on, end.as_of)
    try:
        if with_deposits:
            points = interpolate_deposits(
                start_on,
                start_amount,
                _deposits(spec, account, end.as_of),
                end.as_of,
                end.amount_minor,
                dates,
            )
        else:
            points = interpolate_linear(start_on, start_amount, end.as_of, end.amount_minor, dates)
    except ValueError as exc:
        raise BackfillError(str(exc)) from None
    return BackfillResult(_store(s, account, points))


def _mortgage(s: Session, account: Account, spec: dict) -> BackfillResult:
    start_on, borrowed = _opening(spec, account)
    if s.get(Mortgage, account.id) is None:
        raise BackfillError("set up the mortgage (payment day and rate) before rebuilding it")
    view = build_view(s, account.id, start_on)
    if not view.terms:
        raise BackfillError("enter a rate and payment for the mortgage first")
    _given(s, account, start_on, borrowed)
    if spec.get("opens_account"):
        account.opened_on = start_on
    end = _later_real(s, account, start_on)
    _clear_estimates(s, account)
    terms = [Term(t.effective_from, t.annual_rate_ppm, t.payment_minor) for t in view.terms]
    over = [Overpayment(o.on_date, o.amount_minor) for o in view.overpayments]
    config = s.get(Mortgage, account.id)

    def projected(on: date) -> int:
        return balance_on(start_on, borrowed, config.payment_day, terms, over, on, config.basis)

    miss = end.amount_minor - projected(end.as_of)  # pin the end to the real balance
    span = (end.as_of - start_on).days
    points = [
        (d, projected(d) + div_half_even(miss * (d - start_on).days, span))
        for d in month_ends_between(start_on, end.as_of)
    ]
    note = f"projection differs from the real balance by {abs(miss)} minor units"
    return BackfillResult(_store(s, account, points), note)


def _card_payments(s: Session, spec: dict, until: date) -> list[tuple[date, int]]:
    """Money that left another account to pay the card, as positive amounts in the card's terms.

    A card's own file often omits the payments; they show as outgoing transactions in the
    account it is paid from. Matching is by a text found in their description.
    """
    found: list[tuple[date, int]] = []
    for item in spec.get("payments", []):
        source = s.scalar(select(Account).where(Account.name == str(item.get("from", ""))))
        needle = str(item.get("match", "")).strip().upper()
        if source is None or not needle:
            raise BackfillError(f"payments: unknown account {item.get('from')!r} or empty match")
        rows = s.execute(
            select(
                BankTransaction.posted_on, BankTransaction.amount_minor, BankTransaction.description
            ).where(
                BankTransaction.account_id == source.id,
                BankTransaction.amount_minor < 0,
                BankTransaction.posted_on <= until,
            )
        )
        found += [(posted, -amount) for posted, amount, text in rows if needle in text.upper()]
    return found


def _card(s: Session, account: Account, spec: dict) -> BackfillResult:
    anchor = spec.get("anchor")
    if not isinstance(anchor, dict):
        raise BackfillError("a card needs an 'anchor' with a statement date and balance owed")
    on = _date(anchor.get("on"), "anchor date")
    owed = _amount(anchor.get("amount"), account, "anchor")
    payments = _card_payments(s, spec, on)  # checked first: a bad recipe changes nothing
    _given(s, account, on, owed)
    _clear_estimates(s, account)
    txs = list(
        s.execute(
            select(BankTransaction.posted_on, BankTransaction.amount_minor).where(
                BankTransaction.account_id == account.id, BankTransaction.posted_on <= on
            )
        )
    )
    if not txs:
        return BackfillResult(0, "no transactions to rebuild from")
    # Nothing is known about spending before the card's own file begins, so no earlier points.
    first = min(posted for posted, _ in txs)
    txs += payments
    points = []
    for d in month_ends_between(first, on):
        # Spending (negative) after `d` raised what is owed since; undo it to go back to `d`.
        points.append((d, owed + sum(a for posted, a in txs if d < posted <= on)))
    if any(amount < 0 for _, amount in points):
        # A card cannot be owed a negative amount: the file must be missing the payments.
        raise BackfillError(
            "the transactions do not include the payments made to the card, so its history "
            "cannot be rebuilt from them; enter its monthly balances instead"
        )
    return BackfillResult(_store(s, account, points))


def _balances(s: Session, account: Account, spec: dict) -> BackfillResult:
    """Real balances the owner read off a statement, stored as given."""
    given = spec.get("balances")
    if not isinstance(given, list) or not given:
        raise BackfillError("'balances' needs a list of dates and amounts")
    _clear_estimates(s, account)  # real figures supersede whatever was estimated
    if spec.get("opens_account"):
        account.opened_on = min(_date(item.get("on"), "balance date") for item in given)
    for item in given:
        _given(
            s,
            account,
            _date(item.get("on"), "balance date"),
            _amount(item.get("amount"), account, "balance"),
        )
    return BackfillResult(len(given))


def backfill(s: Session, account: Account, spec: dict) -> BackfillResult:
    method = spec.get("method")
    if method not in METHODS:
        raise BackfillError(f"unknown history method {method!r} (use one of {', '.join(METHODS)})")
    if method == "mortgage":
        return _mortgage(s, account, spec)
    if method == "card":
        return _card(s, account, spec)
    if method == "balances":
        return _balances(s, account, spec)
    return _interpolate(s, account, spec, with_deposits=method == "deposits")
