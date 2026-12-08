"""Bank transaction CSV import (Yonder, Barclays): preview first, commit only if every row is clean.

Amounts are signed from the account holder's side (money out is negative). Neither file has a
transaction id, so a row key is derived from date, amount, description and the order of identical
rows within the file. Text from the file is stored as text and never interpreted.
"""

import csv
import hashlib
import io
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.categories.service import apply_rules
from njord.documents.pdf_text import read_pages
from njord.imports.barclays_statement import Statement, parse_statement
from njord.imports.revolut_statement import is_revolut, parse_revolut
from njord.imports.snapshot_csv import ImportBlocked, ImportFormatError, base_name
from njord.ledger.snapshots import (
    ESTIMATE_SOURCE,
    MARKET_SOURCE,
    SnapshotConflict,
    add_snapshot,
)
from njord.models import Account, BalanceSnapshot, BankTransaction, ImportBatch
from njord.money import AmountError, parse_amount
from njord.security.audit import record_audit

MAX_BYTES = 2_000_000
MAX_ROWS = 20_000
PREVIEW_ROWS = 300
PROFILES = ("yonder", "barclays", "barclays_pdf", "revolut_pdf")
SNAPSHOT_SOURCE = "statement"
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")
_UK = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})")

Status = Literal["new", "duplicate", "error"]


@dataclass(frozen=True)
class TxRow:
    line: int
    status: Status
    posted_on: date | None = None
    amount_minor: int | None = None
    description: str = ""
    category: str | None = None
    row_key: str = ""
    message: str = ""
    file_account: str = ""  # the value of the file's Account column, when it has one


@dataclass(frozen=True)
class FileAccount:
    value: str
    count: int


@dataclass(frozen=True)
class StatementInfo:
    period_start: date
    period_end: date
    start_minor: int
    end_minor: int
    currency: str = "GBP"
    # Whether the opening balance plus the rows read gives the closing balance.
    reconciles: bool | None = None
    balances_new: int = 0  # balance records the import would add (closing, opening, in between)


@dataclass(frozen=True)
class TxPreview:
    file_sha256: str
    profile: str
    rows: list[TxRow]
    counts: dict[str, int]
    can_commit: bool
    file_accounts: list[FileAccount]
    needs_account_choice: bool
    statement: StatementInfo | None = None
    warnings: list[str] = field(default_factory=list)


def _parse_date(text: str) -> date | None:
    text = text.strip()
    try:
        if m := _ISO.match(text):
            year, month, day = (int(g) for g in m.groups())
        elif m := _UK.match(text):
            day, month, year = (int(g) for g in m.groups())
        else:
            return None
        parsed = date(year, month, day)
    except ValueError:
        return None
    return parsed if 1990 <= parsed.year <= 2100 else None


def _read(data: bytes) -> tuple[list[str], list[tuple[int, list[str]]]]:
    if len(data) > MAX_BYTES:
        raise ImportFormatError("file is too large")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ImportFormatError("file is not valid UTF-8") from None
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader, None)
        if not header:
            raise ImportFormatError("file is empty")
        rows: list[tuple[int, list[str]]] = []
        for record in reader:
            if all(not cell.strip() for cell in record):
                continue  # blank and tab-only rows
            rows.append((reader.line_num, record))
            if len(rows) > MAX_ROWS:
                raise ImportFormatError(f"too many rows (maximum {MAX_ROWS})")
    except csv.Error:
        raise ImportFormatError("the file is not a readable CSV") from None
    return [h.strip().lower() for h in header], rows


def file_refs(data: bytes) -> tuple[str, list[str]]:
    """The profile of a CSV and the bank-account values its rows name (empty for Yonder)."""
    header, records = _read(data)
    profile = detect_profile(header)
    if profile is None:
        raise ImportFormatError("the header is not a Yonder or Barclays export")
    if profile == "yonder":
        return profile, []
    refs = {
        row.file_account
        for row in (_parse(profile, header, line, rec, "GBP") for line, rec in records)
        if row.file_account
    }
    return profile, sorted(refs)


def detect_profile(header: list[str]) -> str | None:
    names = set(header)
    if {"date/time of transaction", "description", "amount (gbp)", "debit or credit"} <= names:
        return "yonder"
    if {"date", "amount", "memo", "number"} <= names:
        return "barclays"
    return None


def _key(posted: date, amount: int, description: str, seen: dict[tuple, int]) -> str:
    base = (posted.isoformat(), amount, description.strip().lower())
    seen[base] = seen.get(base, 0) + 1
    raw = f"{base[0]}|{base[1]}|{base[2]}|{seen[base]}"
    return hashlib.sha256(raw.encode()).hexdigest()


def _parse(profile: str, header: list[str], line: int, record: list[str], currency: str) -> TxRow:
    if len(record) != len(header):
        return TxRow(
            line, "error", message="the row has a different number of columns than the header"
        )
    cell = dict(zip(header, (c.strip() for c in record), strict=True))
    owner = cell.get("account", "")[:100] if profile == "barclays" else ""
    try:
        if profile == "yonder":
            posted = _parse_date(cell["date/time of transaction"])
            direction = cell["debit or credit"].lower()
            if direction not in ("debit", "credit"):
                return TxRow(line, "error", message="Debit or Credit must be 'Debit' or 'Credit'")
            magnitude = abs(parse_amount(cell["amount (gbp)"].lstrip("-+"), "GBP"))
            amount = -magnitude if direction == "debit" else magnitude
            description, category = cell["description"], cell.get("category") or None
        else:
            posted = _parse_date(cell["date"])
            amount = parse_amount(cell["amount"], currency)
            # The bank pads the memo with spaces and tabs between its parts.
            description, category = " ".join(cell["memo"].split()), cell.get("subcategory") or None
    except AmountError as exc:
        return TxRow(line, "error", message=str(exc), file_account=owner)
    if posted is None:
        return TxRow(
            line,
            "error",
            message="the date is missing or not DD/MM/YYYY or YYYY-MM-DD",
            file_account=owner,
        )
    description = description[:300]
    return TxRow(
        line,
        "new",
        posted,
        amount,
        description,
        category[:80] if category else None,
        file_account=owner,
    )


def _statement_rows(statement: Statement) -> list[TxRow]:
    rows = [
        TxRow(
            r.line,
            "new",
            r.posted_on,
            r.amount_minor,
            r.description,
            None,
            "",
            "",
            statement.account,
        )
        for r in statement.rows
    ]
    rows += [
        TxRow(line, "error", message=message, file_account=statement.account)
        for line, message in statement.problems
    ]
    return rows


def _analyse(db: Session, data: bytes, account_id: int, profile: str, file_account: str | None):
    account = db.get(Account, account_id)
    if account is None:
        raise ImportFormatError("unknown account")
    if profile not in (*PROFILES, "auto"):
        raise ImportFormatError(f"unknown profile: {profile!r}")
    statement: Statement | None = None
    statements: dict[str, Statement] = {}
    if data.startswith(b"%PDF-"):
        if len(data) > MAX_BYTES:
            raise ImportFormatError("file is too large")
        pages = read_pages(data)
        if is_revolut(pages):
            detected = "revolut_pdf"
            statements = parse_revolut(pages)
        else:
            detected = "barclays_pdf"
            single = parse_statement(pages)
            statements = {single.account: single}
        if profile not in ("auto", detected):
            raise ImportFormatError(f"the file looks like a {detected} export, not {profile}")
        parsed = [row for st in statements.values() for row in _statement_rows(st)]
    else:
        header, records = _read(data)
        csv_profile = detect_profile(header)
        if csv_profile is None:
            raise ImportFormatError("the header is not a Yonder or Barclays export")
        detected = csv_profile
        if profile != "auto" and profile != detected:
            raise ImportFormatError(f"the file looks like a {detected} export, not {profile}")
        if detected == "yonder" and account.currency != "GBP":
            raise ImportFormatError("Yonder amounts are in GBP; choose a GBP account")
        parsed = [_parse(detected, header, line, rec, account.currency) for line, rec in records]
    counts: dict[str, int] = {}
    for r in parsed:
        if r.status != "error" or r.file_account:
            counts[r.file_account] = counts.get(r.file_account, 0) + 1
    file_accounts = [FileAccount(v, n) for v, n in sorted(counts.items())]
    needs_choice = len(file_accounts) > 1 and file_account is None
    if file_account is not None:
        if file_account not in counts:
            raise ImportFormatError("that account does not appear in the file")
        # Rows of other accounts are skipped; an error row that cannot be attributed still blocks.
        parsed = [
            r
            for r in parsed
            if r.file_account == file_account or (r.status == "error" and not r.file_account)
        ]
    if statements:
        key = file_account if file_account is not None else None
        if key is None and len(statements) == 1:
            key = next(iter(statements))
        statement = statements.get(key) if key is not None else None
    if statement is not None and statement.currency != account.currency:
        raise ImportFormatError(
            f"this statement is in {statement.currency}; choose a {statement.currency} account"
        )
    if statement is not None:
        ref = statement.account[:40]  # a statement names its own account, even with no rows
    elif file_account is not None:
        ref = file_account[:40]
    else:
        ref = file_accounts[0].value[:40] if len(file_accounts) == 1 else ""
    if ref and account.source_ref and account.source_ref != ref:
        raise ImportBlocked(
            f"this file belongs to a bank account ending {ref[-4:]}, but this account was set up "
            f"from one ending {account.source_ref[-4:]}"
        )
    seen: dict[tuple, int] = {}
    keyed = [
        TxRow(
            r.line,
            r.status,
            r.posted_on,
            r.amount_minor,
            r.description,
            r.category,
            _key(r.posted_on, r.amount_minor, r.description, seen) if r.status == "new" else "",
            r.message,
            r.file_account,
        )
        for r in parsed
    ]
    existing = set(
        db.scalars(select(BankTransaction.row_key).where(BankTransaction.account_id == account_id))
    )
    rows = [
        TxRow(
            r.line,
            "duplicate",
            r.posted_on,
            r.amount_minor,
            r.description,
            r.category,
            r.row_key,
            file_account=r.file_account,
        )
        if r.status == "new" and r.row_key in existing
        else r
        for r in keyed
    ]
    return account, detected, rows, file_accounts, needs_choice, statement, ref


def statement_balances(statement: Statement) -> list[tuple[date, int]]:
    """The real balances a statement gives, as the import records them: the closing balance,
    those along the way, and the opening one as the previous day's closing balance."""
    return [
        (statement.period_end, statement.end_minor),
        *statement.balances,
        (statement.period_start - timedelta(days=1), statement.start_minor),
    ]


def _reconciles(statement: Statement) -> bool:
    """Whether the opening balance plus the rows read gives the closing balance."""
    total = statement.start_minor + sum(r.amount_minor for r in statement.rows)
    return total == statement.end_minor


def _new_balances(db: Session, account_id: int, statement: Statement) -> int:
    """How many of the statement's balances have no real balance recorded on their day yet."""
    days = {on for on, _ in statement_balances(statement)}
    taken = set(
        db.scalars(
            select(BalanceSnapshot.as_of).where(
                BalanceSnapshot.account_id == account_id,
                BalanceSnapshot.as_of.in_(days),
                BalanceSnapshot.source.not_in((ESTIMATE_SOURCE, MARKET_SOURCE)),
            )
        )
    )
    return len(days - taken)


def _overlap_warnings(db: Session, account_id: int, detected: str, rows: list[TxRow]) -> list[str]:
    """New rows that look like payments already imported from another kind of file.

    A CSV and a PDF describe one payment with different words, so their row keys differ and the
    importer cannot tell they are the same. Date and amount are only a hint, so this warns.
    """
    other = {
        (posted, amount)
        for posted, amount in db.execute(
            select(BankTransaction.posted_on, BankTransaction.amount_minor)
            .join(ImportBatch, ImportBatch.id == BankTransaction.import_batch_id)
            .where(
                BankTransaction.account_id == account_id,
                ImportBatch.parser != f"tx_{detected}/1",
            )
        )
    }
    hits = sum(1 for r in rows if r.status == "new" and (r.posted_on, r.amount_minor) in other)
    if not hits:
        return []
    return [
        f"{hits} new {'row has' if hits == 1 else 'rows have'} the same date and amount as "
        "transactions already imported from a different kind of file. Check they are not the "
        "same payments before importing."
    ]


def preview(
    db: Session,
    data: bytes,
    account_id: int,
    profile: str = "auto",
    file_account: str | None = None,
) -> TxPreview:
    _, detected, rows, file_accounts, needs_choice, statement, _ = _analyse(
        db, data, account_id, profile, file_account
    )
    counts = {s: sum(1 for r in rows if r.status == s) for s in ("new", "duplicate", "error")}
    shown = [r for r in rows if r.status == "error"] + [r for r in rows if r.status != "error"][
        :PREVIEW_ROWS
    ]
    shown.sort(key=lambda r: r.line)
    return TxPreview(
        hashlib.sha256(data).hexdigest(),
        detected,
        [] if needs_choice else shown,
        counts,
        counts["error"] == 0 and not needs_choice,
        file_accounts if len(file_accounts) > 1 else [],
        needs_choice,
        StatementInfo(
            statement.period_start,
            statement.period_end,
            statement.start_minor,
            statement.end_minor,
            statement.currency,
            _reconciles(statement),
            _new_balances(db, account_id, statement),
        )
        if statement
        else None,
        _overlap_warnings(db, account_id, detected, rows),
    )


def commit(
    db: Session,
    data: bytes,
    account_id: int,
    profile: str,
    actor_user_id: int | None,
    file_account: str | None = None,
    file_name: str | None = None,
) -> tuple[ImportBatch, int]:
    account, detected, rows, _, needs_choice, statement, ref = _analyse(
        db, data, account_id, profile, file_account
    )
    if needs_choice:
        raise ImportBlocked("this file holds several accounts; choose which one to import")
    if any(r.status == "error" for r in rows):
        raise ImportBlocked("fix the rows with errors before importing")
    # One batch per file and target, so provenance is never shared between two accounts.
    target = f"|{account.id}|{file_account or ''}".encode()
    digest = hashlib.sha256(data + target).hexdigest()
    batch = db.scalar(select(ImportBatch).where(ImportBatch.file_sha256 == digest))
    new_rows = [r for r in rows if r.status == "new"]
    # Writes below happen in one transaction: a conflict raises before anything is committed.
    if batch is None:
        batch = ImportBatch(
            file_sha256=digest,
            parser=f"tx_{detected}/1",
            row_count=len(new_rows),
            actor_user_id=actor_user_id,
            account_id=account.id,
            file_name=base_name(file_name),
        )
        db.add(batch)
        db.flush()
    if statement is not None:
        # The statement's end balance is a fact about the account: record it as a snapshot. A
        # different value already stored for that date blocks the import.
        try:
            # The closing balance, real balances the file gives along the way, and the start
            # balance as the previous day's end balance: it gives a month with no earlier
            # statement its opening figure, and a break in the chain blocks the import.
            for when, amount in statement_balances(statement):
                add_snapshot(db, account.id, when, amount, SNAPSHOT_SOURCE, batch.id)
        except SnapshotConflict as exc:
            raise ImportBlocked(str(exc)) from None
    if ref and account.source_ref is None:
        account.source_ref = ref
    for r in new_rows:
        db.add(
            BankTransaction(
                account_id=account.id,
                posted_on=r.posted_on,
                amount_minor=r.amount_minor,
                currency=account.currency,
                description=r.description,
                category=r.category,
                row_key=r.row_key,
                import_batch_id=batch.id,
            )
        )
    db.flush()
    apply_rules(db, account.id)  # new payments to a payee the owner already named
    record_audit(
        db, actor_user_id, "import.transactions", f"account:{account.id}", {"rows": len(new_rows)}
    )
    return batch, len(new_rows)
