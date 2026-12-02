"""Fixed-rate terms on savings and cash ISA accounts, and the estimate they give."""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.accounts.service import AccountError
from njord.accounts.types import ACCOUNT_TYPES
from njord.ledger.snapshots import NotFound, SnapshotPoint, balance_as_of
from njord.models import Account, SavingsTerm
from njord.money import format_ppm
from njord.savings.engine import RateTerm, accrue, term_at

DEFAULT_TYPES = ("savings", "cash_isa")
MATURITY_WARNING_DAYS = 60
MAX_AER_PPM = 1_000_000


@dataclass
class SavingsView:
    account: Account
    terms: list[SavingsTerm]
    current: SavingsTerm | None
    balance: SnapshotPoint | None
    accrued_minor: int
    accrued_to: date


def _asset_account(s: Session, account_id: int) -> Account:
    account = s.get(Account, account_id)
    if account is None:
        raise NotFound("no such account")
    if ACCOUNT_TYPES[account.type].kind != "asset":
        raise AccountError("only an asset account can have a savings rate")
    return account


def add_term(
    s: Session,
    account_id: int,
    effective_from: date,
    aer_ppm: int,
    fixed_until: date | None,
) -> SavingsTerm:
    _asset_account(s, account_id)
    if not 0 <= aer_ppm <= MAX_AER_PPM:
        raise AccountError("the rate must be between 0% and 100%")
    if fixed_until is not None and fixed_until < effective_from:
        raise AccountError("the fixed rate cannot end before it starts")
    clash = s.scalar(
        select(SavingsTerm).where(
            SavingsTerm.account_id == account_id, SavingsTerm.effective_from == effective_from
        )
    )
    if clash is not None:
        raise AccountError(f"a rate already starts on {effective_from}; delete it first")
    term = SavingsTerm(
        account_id=account_id,
        effective_from=effective_from,
        aer_ppm=aer_ppm,
        fixed_until=fixed_until,
    )
    s.add(term)
    s.flush()
    return term


def delete_term(s: Session, account_id: int, term_id: int) -> None:
    term = s.get(SavingsTerm, term_id)
    if term is None or term.account_id != account_id:
        raise NotFound("no such rate")
    s.delete(term)


def terms_for(s: Session, account_id: int) -> list[SavingsTerm]:
    return list(
        s.scalars(
            select(SavingsTerm)
            .where(SavingsTerm.account_id == account_id)
            .order_by(SavingsTerm.effective_from)
        )
    )


def engine_terms(terms: list[SavingsTerm]) -> list[RateTerm]:
    return [RateTerm(t.effective_from, t.aer_ppm, t.fixed_until) for t in terms]


def savings_accounts(s: Session) -> list[Account]:
    """Savings and cash ISA accounts, plus any other asset account that has a rate."""
    with_terms = set(s.scalars(select(SavingsTerm.account_id)))
    accounts = s.scalars(select(Account).where(Account.status == "active").order_by(Account.id))
    return [a for a in accounts if a.type in DEFAULT_TYPES or a.id in with_terms]


def build_view(s: Session, account: Account, today: date) -> SavingsView:
    terms = terms_for(s, account.id)
    balance = balance_as_of(s, account.id, today)
    current = None
    if terms:
        rate = term_at(engine_terms(terms), today)
        current = next((t for t in terms if rate and t.effective_from == rate.effective_from), None)
    accrued = (
        accrue(balance.amount_minor, balance.as_of, today, engine_terms(terms))
        if balance is not None and terms
        else 0
    )
    return SavingsView(account, terms, current, balance, accrued, today)


def rate_text(ppm: int) -> str:
    return format_ppm(ppm)
