from datetime import date

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from njord.accounts.types import ACCOUNT_TYPES
from njord.ledger.snapshots import NotFound
from njord.models import (
    Account,
    AccountOwner,
    AppMeta,
    BalanceSnapshot,
    BankTransaction,
    HouseholdMember,
    ImportBatch,
    Institution,
    MortgageOverpayment,
    MortgageTerm,
    Position,
    SavingsTerm,
    ScheduledFlow,
)
from njord.money import BASIS_POINTS, CURRENCY_EXPONENT


class AccountError(ValueError):
    pass


class OwnershipError(AccountError):
    pass


def equal_shares(n: int) -> list[int]:
    """Split 10000 basis points as evenly as possible; earlier owners take the remainder."""
    if n < 1:
        raise OwnershipError("an account needs at least one owner")
    base, extra = divmod(BASIS_POINTS, n)
    return [base + (1 if i < extra else 0) for i in range(n)]


def create_member(s: Session, name: str) -> HouseholdMember:
    member = HouseholdMember(name=name.strip())
    s.add(member)
    s.flush()
    return member


def create_institution(s: Session, name: str) -> Institution:
    inst = Institution(name=name.strip())
    s.add(inst)
    s.flush()
    return inst


def _validate_owners(s: Session, account_type: str, owners: dict[int, int]) -> None:
    if not owners:
        raise OwnershipError("an account needs at least one owner")
    if any(share <= 0 or share > BASIS_POINTS for share in owners.values()):
        raise OwnershipError("each share must be between 1 and 10000 basis points")
    if sum(owners.values()) != BASIS_POINTS:
        raise OwnershipError("shares must total 10000 basis points (100%)")
    known = set(s.scalars(select(HouseholdMember.id).where(HouseholdMember.id.in_(owners))))
    if known != set(owners):
        raise OwnershipError("unknown household member")
    if ACCOUNT_TYPES[account_type].single_owner and len(owners) > 1:
        raise OwnershipError(f"{account_type} accounts cannot be jointly owned")


# The highest id of an account a person has deleted. SQLite would give it to the next account,
# and an import previewed for the deleted one would then land there.
RETIRED_ID_KEY = "retired_account_id"


def _retire_id(s: Session, account_id: int) -> None:
    """Never give a deleted account's id to another account."""
    row = s.get(AppMeta, RETIRED_ID_KEY)
    if row is None or int(row.value) < account_id:
        s.merge(AppMeta(key=RETIRED_ID_KEY, value=str(account_id)))


def _id_after_retired(s: Session) -> int | None:
    """The id a new account must take to stay clear of deleted ones; None lets SQLite choose."""
    row = s.get(AppMeta, RETIRED_ID_KEY)
    if row is None or (s.scalar(select(func.max(Account.id))) or 0) >= int(row.value):
        return None
    return int(row.value) + 1


def create_account(
    s: Session,
    *,
    institution_id: int,
    name: str,
    type: str,
    currency: str,
    owners: dict[int, int] | None = None,
    member_ids: list[int] | None = None,
) -> Account:
    if type not in ACCOUNT_TYPES:
        raise AccountError(f"unknown account type: {type!r}")
    if currency not in CURRENCY_EXPONENT:
        raise AccountError(f"unknown currency: {currency!r}")
    if owners is None:
        ids = member_ids or []
        owners = dict(zip(ids, equal_shares(len(ids)), strict=True)) if ids else {}
    _validate_owners(s, type, owners)
    account = Account(
        id=_id_after_retired(s),
        institution_id=institution_id,
        name=name.strip(),
        type=type,
        currency=currency,
    )
    s.add(account)
    s.flush()
    s.add_all(
        AccountOwner(account_id=account.id, member_id=m, share_bp=share)
        for m, share in owners.items()
    )
    s.flush()
    return account


def set_owners(s: Session, account_id: int, owners: dict[int, int]) -> None:
    account = s.get(Account, account_id)
    if account is None:
        raise AccountError("unknown account")
    _validate_owners(s, account.type, owners)
    s.execute(delete(AccountOwner).where(AccountOwner.account_id == account_id))
    s.add_all(
        AccountOwner(account_id=account_id, member_id=m, share_bp=share)
        for m, share in owners.items()
    )
    s.flush()


def close_account(s: Session, account_id: int, on: date) -> None:
    account = s.get(Account, account_id)
    if account is None:
        raise AccountError("unknown account")
    account.status = "closed"
    account.closed_on = on
    s.flush()


def usage(s: Session, account_id: int) -> dict[str, int]:
    """What deleting the account would erase (flows are only unlinked, never deleted)."""
    if s.get(Account, account_id) is None:
        raise NotFound("no such account")

    def count(model) -> int:
        return (
            s.scalar(select(func.count()).select_from(model).where(model.account_id == account_id))
            or 0
        )

    return {
        "snapshots": count(BalanceSnapshot),
        "transactions": count(BankTransaction),
        "positions": count(Position),
        "flows": count(ScheduledFlow),
    }


class AccountInUse(AccountError):
    """The account holds figures in its currency, so its currency cannot change."""


def set_currency(s: Session, account_id: int, currency: str) -> Account:
    """A new currency, only while nothing is stored in the old one (a different currency is a
    different account: its balances, payments and terms would all change meaning)."""
    account = s.get(Account, account_id)
    if account is None:
        raise NotFound("no such account")
    if currency not in CURRENCY_EXPONENT:
        raise AccountError(f"unknown currency: {currency!r}")
    held = usage(s, account_id)
    terms = sum(
        s.scalar(select(func.count()).select_from(model).where(model.account_id == account_id)) or 0
        for model in (MortgageTerm, MortgageOverpayment, SavingsTerm)
    )
    stored = [
        what
        for what, n in (
            ("balances", held["snapshots"]),
            ("payments", held["transactions"]),
            ("share positions", held["positions"]),
            ("rates or terms", terms),
        )
        if n
    ]
    if stored:
        raise AccountInUse(
            f"{account.name} already holds {', '.join(stored)} in {account.currency}: "
            "add a new account in the other currency instead"
        )
    account.currency = currency
    s.flush()
    return account


def delete_account(s: Session, account_id: int) -> None:
    """Erase an account and the history that belongs to it. Closing keeps history; this does not.

    Flows that pointed at the account stay (they still describe real money moving) but lose the
    link. Everything else that hangs off the account goes with it.
    """
    account = s.get(Account, account_id)
    if account is None:
        raise NotFound("no such account")
    s.execute(
        update(ScheduledFlow).where(ScheduledFlow.account_id == account_id).values(account_id=None)
    )
    s.execute(
        update(ImportBatch).where(ImportBatch.account_id == account_id).values(account_id=None)
    )
    s.execute(delete(BankTransaction).where(BankTransaction.account_id == account_id))
    s.execute(delete(BalanceSnapshot).where(BalanceSnapshot.account_id == account_id))
    s.delete(account)
    _retire_id(s, account_id)
    s.flush()
