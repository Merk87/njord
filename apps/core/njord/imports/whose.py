"""Which account an unnamed file carries on from, told from stored data only.

A file carries on from an account when its opening balance is the one the account had reached just
before it begins, and it holds every payment the account already has in its days. Nothing here
writes to the database or logs.
"""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.accounts.types import ACCOUNT_TYPES
from njord.documents.pdf_text import read_pages
from njord.imports import transactions as tx_import
from njord.imports.barclays_statement import Statement
from njord.imports.formats import balance_check
from njord.imports.revolut_statement import parse_revolut
from njord.imports.snapshot_csv import ImportFormatError
from njord.ledger.snapshots import ESTIMATE_SOURCE, MARKET_SOURCE
from njord.models import (
    Account,
    BalanceSnapshot,
    BankTransaction,
    ImportBatch,
    Institution,
)

MIN_REF_DIGITS = 6
# What `Account.source_ref` keeps: digits beyond it are lost and cannot identify anything.
REF_LENGTH = Account.__table__.c.source_ref.type.length
# How long before a file begins the recorded balance it is compared with may be.
MAX_BALANCE_AGE = timedelta(days=45)


@dataclass(frozen=True)
class FileFacts:
    begins_on: date | None  # None when the file has no payment and no period
    ends_on: date | None
    payments: tuple[tuple[date, int], ...]  # signed minor units, in file order
    opening_minor: int | None = None  # as the file prints it
    owed: bool = False  # the opening balance is money owed


@dataclass(frozen=True)
class Possible:
    accounts: list[Account]  # offered, by id
    received: frozenset[int]  # those that already received this kind of file


def names_account(ref: str | None) -> bool:
    """Whether a bank reference identifies one account."""
    if ref is None or len(ref) > REF_LENGTH:
        return False
    return len(re.findall(r"\d", ref)) >= MIN_REF_DIGITS


def _facts(
    payments: Iterable[tuple[date, int]], opening: int | None = None, owed: bool = False
) -> FileFacts:
    """Facts of a file with no printed period: it runs from its first payment to its last."""
    found = tuple(payments)
    days = [on for on, _ in found]
    return FileFacts(min(days, default=None), max(days, default=None), found, opening, owed)


def file_facts(
    db: Session,
    data: bytes,
    profile: str,
    currency: str,
    file_account: str | None,
    statement: Statement | None = None,
) -> FileFacts:
    """The days, payments and opening balance of a file, or of one account's part of it.

    `profile` is "revolut_pdf", "yonder", "barclays" or "format:<id>". A `statement` already
    parsed from `data` is not parsed again.
    """
    if profile == "revolut_pdf":
        wanted = file_account or f"Revolut {currency}"
        if statement is None:
            statement = parse_revolut(read_pages(data)).get(wanted)
        # Another account's balance and payments must never stand as this one's evidence.
        if statement is None or (statement.account, statement.currency) != (wanted, currency):
            raise ImportFormatError("that account does not appear in the file")
        return FileFacts(
            statement.period_start,
            statement.period_end,
            tuple((r.posted_on, r.amount_minor) for r in statement.rows),
            statement.start_minor,
        )
    if profile in ("yonder", "barclays"):
        header, records = tx_import._read(data)
        rows = (tx_import._parse(profile, header, line, rec, currency) for line, rec in records)
        return _facts(
            (r.posted_on, r.amount_minor)
            for r in rows
            if r.status != "error" and (file_account is None or r.file_account == file_account)
        )
    return _format_facts(db, data, profile, file_account)


def _format_facts(db: Session, data: bytes, profile: str, file_account: str | None) -> FileFacts:
    format_id = tx_import._format_id(profile)
    if format_id is None:
        raise ImportFormatError("unknown format")
    csv = tx_import._any_csv(data)
    mapping = tx_import._format_mapping(tx_import._stored_format(db, csv, format_id), csv)
    rows = [
        r
        for r in tx_import._read_format_rows(csv, mapping)
        if file_account is None or tx_import._format_ref(r.account) == file_account
    ]
    readable = [
        r
        for r in rows
        if r.error is None and r.posted_on is not None and r.amount_minor is not None
    ]
    payments = [(r.posted_on, r.amount_minor) for r in readable]
    owed = mapping.balance_owed
    opening = None
    if (
        mapping.balance is not None
        and len(readable) == len(rows)
        and all(r.balance_minor is not None for r in rows)
        and len({on for on, _ in payments}) >= 2
    ):
        check = balance_check(rows, owed)
        ordered = rows[::-1] if check.newest_first else rows
        in_order = all(
            a.posted_on <= b.posted_on for a, b in zip(ordered, ordered[1:], strict=False)
        )
        if check.state == "ok" and in_order:
            first = ordered[0]
            moved = -first.amount_minor if owed else first.amount_minor
            opening = first.balance_minor - moved
    return _facts(payments, opening, owed)


def possible(
    db: Session, profile: str, currency: str, ref: str | None, at_bank: list[Account]
) -> Possible:
    """The accounts a file could be: those that had a file of this kind, and those `at_bank`.

    Only open accounts in the file's currency, and none holding another reference than the file's:
    the importer would refuse it. Sharing a reference never makes an account possible.
    """
    had = set(
        db.scalars(
            select(ImportBatch.account_id).where(
                ImportBatch.parser == f"tx_{profile}/1",
                ImportBatch.status != "undone",
                ImportBatch.account_id.is_not(None),
            )
        )
    )
    candidates = {a.id: a for a in at_bank}
    candidates |= {a.id: a for a in db.scalars(select(Account).where(Account.id.in_(had)))}
    accounts = [
        a
        for _, a in sorted(candidates.items())
        if a.status == "active"
        and a.currency == currency
        and not (ref and a.source_ref and a.source_ref != ref[:REF_LENGTH])
    ]
    return Possible(accounts, frozenset(had & {a.id for a in accounts}))


def at_format_bank(db: Session, bank: str) -> list[Account]:
    """The accounts at a saved format's bank that could have its CSV."""
    rows = db.execute(
        select(Account, Institution.name)
        .join(Institution, Institution.id == Account.institution_id)
        .where(Account.type.not_in(("mortgage", "property")))
        .order_by(Account.id)
    )
    wanted = bank.strip().casefold()
    return [a for a, name in rows if name.strip().casefold() == wanted]


def _matches(db: Session, facts: FileFacts, account: Account) -> bool:
    """Whether the account had reached the file's opening balance, and holds no payment in the
    file's days that the file does not."""
    liability = ACCOUNT_TYPES[account.type].kind == "liability"
    if facts.owed != liability:
        return False
    last = db.execute(
        select(BalanceSnapshot.as_of, BalanceSnapshot.amount_minor)
        .where(
            BalanceSnapshot.account_id == account.id,
            BalanceSnapshot.as_of < facts.begins_on,
            BalanceSnapshot.source.not_in((ESTIMATE_SOURCE, MARKET_SOURCE)),
        )
        .order_by(BalanceSnapshot.as_of.desc())
        .limit(1)
    ).first()
    if last is None or facts.begins_on - last.as_of > MAX_BALANCE_AGE:
        return False
    stored = db.execute(
        select(BankTransaction.posted_on, BankTransaction.amount_minor).where(
            BankTransaction.account_id == account.id,
            BankTransaction.posted_on > last.as_of,
            BankTransaction.posted_on <= facts.ends_on,
        )
    ).all()
    since = sum(amount for on, amount in stored if on < facts.begins_on)
    if facts.opening_minor != last.amount_minor + (-since if liability else since):
        return False
    held = Counter((on, amount) for on, amount in stored if on >= facts.begins_on)
    return held <= Counter(facts.payments)


def carries_on(db: Session, facts: FileFacts, among: Possible) -> Account | None:
    """The one possible account the file carries on from, if it has had a file of this kind.

    None when no account matches, when several do, or when the only match has had no such file.
    """
    if facts.begins_on is None or not facts.opening_minor:
        return None
    found = [a for a in among.accounts if _matches(db, facts, a)]
    if len(found) == 1 and found[0].id in among.received:
        return found[0]
    return None


def likely(db: Session, facts: FileFacts, among: Possible) -> int | None:
    """The only possible account with no payment later than the day the file begins."""
    if facts.begins_on is None:
        return None
    ahead = set(
        db.scalars(
            select(BankTransaction.account_id)
            .where(
                BankTransaction.account_id.in_([a.id for a in among.accounts]),
                BankTransaction.posted_on > facts.begins_on,
            )
            .distinct()
        )
    )
    behind = [a.id for a in among.accounts if a.id not in ahead]
    return behind[0] if len(behind) == 1 else None
