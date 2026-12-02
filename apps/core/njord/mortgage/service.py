"""Mortgage settings, terms and overpayments, and the computed view served to the dashboard."""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.accounts.service import AccountError
from njord.ledger.snapshots import NotFound
from njord.models import Account, BalanceSnapshot, Mortgage, MortgageOverpayment, MortgageTerm
from njord.money import format_ppm
from njord.mortgage.engine import (
    BASES,
    Drift,
    Overpayment,
    Projection,
    Term,
    drift,
    months_between,
    next_payment_date,
    project,
)


@dataclass
class MortgageView:
    account: Account
    config: Mortgage | None
    terms: list[MortgageTerm]
    overpayments: list[MortgageOverpayment]
    anchor: tuple[date, int] | None
    projection: Projection | None
    drift: list[Drift]
    current_term: MortgageTerm | None
    months_left: int | None


MAX_RATE_PPM = 1_000_000  # 100% a year


def _mortgage_account(s: Session, account_id: int) -> Account:
    account = s.get(Account, account_id)
    if account is None:
        raise NotFound("no such account")
    if account.type != "mortgage":
        raise AccountError("only a mortgage account can have mortgage settings")
    return account


def configure(s: Session, account_id: int, payment_day: int, basis: str) -> Mortgage:
    _mortgage_account(s, account_id)
    if not 1 <= payment_day <= 28:
        raise AccountError("payment day must be between 1 and 28")
    if basis not in BASES:
        raise AccountError("interest basis must be 'daily', 'monthly' or 'month_end'")
    row = s.get(Mortgage, account_id)
    if row is None:
        row = Mortgage(account_id=account_id, payment_day=payment_day, basis=basis)
        s.add(row)
    else:
        row.payment_day, row.basis = payment_day, basis
    s.flush()
    return row


def _configured(s: Session, account_id: int) -> Mortgage:
    row = s.get(Mortgage, account_id)
    if row is None:
        _mortgage_account(s, account_id)
        raise AccountError("set the payment day and interest basis first")
    return row


def add_term(
    s: Session, account_id: int, effective_from: date, annual_rate_ppm: int, payment_minor: int
) -> MortgageTerm:
    _configured(s, account_id)
    if annual_rate_ppm < 0 or payment_minor < 0:
        raise AccountError("rate and payment cannot be negative")
    if annual_rate_ppm > MAX_RATE_PPM:
        raise AccountError("the rate cannot be above 100%")
    clash = s.scalar(
        select(MortgageTerm).where(
            MortgageTerm.account_id == account_id, MortgageTerm.effective_from == effective_from
        )
    )
    if clash is not None:
        raise AccountError(f"a rate and payment already start on {effective_from}; delete it first")
    term = MortgageTerm(
        account_id=account_id,
        effective_from=effective_from,
        annual_rate_ppm=annual_rate_ppm,
        payment_minor=payment_minor,
    )
    s.add(term)
    s.flush()
    return term


def add_overpayment(
    s: Session, account_id: int, on: date, amount_minor: int, note: str
) -> MortgageOverpayment:
    _configured(s, account_id)
    if amount_minor <= 0:
        raise AccountError("an overpayment must be greater than zero")
    row = MortgageOverpayment(
        account_id=account_id, on_date=on, amount_minor=amount_minor, note=note.strip()[:200]
    )
    s.add(row)
    s.flush()
    return row


def delete_term(s: Session, account_id: int, term_id: int) -> None:
    row = s.get(MortgageTerm, term_id)
    if row is None or row.account_id != account_id:
        raise NotFound("no such rate")
    s.delete(row)
    s.flush()


def delete_overpayment(s: Session, account_id: int, overpayment_id: int) -> None:
    row = s.get(MortgageOverpayment, overpayment_id)
    if row is None or row.account_id != account_id:
        raise NotFound("no such overpayment")
    s.delete(row)
    s.flush()


def mortgage_accounts(s: Session) -> list[Account]:
    return list(
        s.scalars(
            select(Account)
            .where(Account.type == "mortgage", Account.status == "active")
            .order_by(Account.name)
        )
    )


def build_view(s: Session, account_id: int, today: date) -> MortgageView:
    account = _mortgage_account(s, account_id)
    config = s.get(Mortgage, account_id)
    snaps = list(
        s.scalars(
            select(BalanceSnapshot)
            .where(BalanceSnapshot.account_id == account_id, BalanceSnapshot.as_of <= today)
            .order_by(BalanceSnapshot.as_of, BalanceSnapshot.id)
        )
    )
    anchor = (snaps[-1].as_of, snaps[-1].amount_minor) if snaps else None
    terms: list[MortgageTerm] = []
    overpayments: list[MortgageOverpayment] = []
    if config is not None:
        terms = list(
            s.scalars(
                select(MortgageTerm)
                .where(MortgageTerm.account_id == account_id)
                .order_by(MortgageTerm.effective_from)
            )
        )
        overpayments = list(
            s.scalars(
                select(MortgageOverpayment)
                .where(MortgageOverpayment.account_id == account_id)
                .order_by(MortgageOverpayment.on_date)
            )
        )
    projection = None
    drifts: list[Drift] = []
    current = None
    months_left = None
    if config is not None and anchor is not None and terms:
        engine_terms = [Term(t.effective_from, t.annual_rate_ppm, t.payment_minor) for t in terms]
        engine_over = [Overpayment(o.on_date, o.amount_minor) for o in overpayments]
        projection = project(
            anchor[0], anchor[1], config.payment_day, engine_terms, engine_over, config.basis
        )
        dated = [(x.as_of, x.amount_minor) for x in snaps]
        drifts = drift(dated, config.payment_day, engine_terms, engine_over, config.basis)
        in_force = [t for t in terms if t.effective_from <= today]
        current = in_force[-1] if in_force else terms[0]
        if projection.repaid_on is not None:
            months_left = max(months_between(today, projection.repaid_on), 0)
    return MortgageView(
        account, config, terms, overpayments, anchor, projection, drifts, current, months_left
    )


WHAT_IF_MONTHS = 600  # as far as the normal projection looks


def what_if(v: MortgageView, extra_minor: int) -> Projection | None:
    """The projection with `extra_minor` overpaid on every payment date from the anchor on, by
    the same engine as the normal one. None when the mortgage cannot be projected."""
    if v.projection is None or v.config is None or v.anchor is None:
        return None
    if extra_minor <= 0 or extra_minor > v.anchor[1]:
        raise AccountError("the extra amount must be above zero and no more than the balance")
    extras: list[Overpayment] = []
    on = v.anchor[0]
    for _ in range(WHAT_IF_MONTHS):
        on = next_payment_date(on, v.config.payment_day)
        extras.append(Overpayment(on, extra_minor))
    return project(
        v.anchor[0],
        v.anchor[1],
        v.config.payment_day,
        [Term(t.effective_from, t.annual_rate_ppm, t.payment_minor) for t in v.terms],
        [Overpayment(o.on_date, o.amount_minor) for o in v.overpayments] + extras,
        v.config.basis,
    )


def overpaid_in_year(v: MortgageView, year: int) -> int:
    return sum(o.amount_minor for o in v.overpayments if o.on_date.year == year)


def rate_text(ppm: int) -> str:
    return format_ppm(ppm)
