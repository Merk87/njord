"""Bank transaction CSV import (Yonder, Barclays): preview first, commit only if every row is clean.

Amounts are signed from the account holder's side (money out is negative). Neither file has a
transaction id, so a row key is derived from date, amount, description and the order of identical
rows within the file. Text from the file is stored as text and never interpreted.
"""

import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import TYPE_CHECKING, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.accounts.types import ACCOUNT_TYPES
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
from njord.models import Account, BalanceSnapshot, BankTransaction, ImportBatch, ImportFormat
from njord.money import AmountError, parse_amount
from njord.security.audit import record_audit

# `any_csv` and `formats` import the size limits below, so they are imported where they are used.
if TYPE_CHECKING:
    from njord.imports.any_csv import AnyCsv
    from njord.imports.formats import Mapping, ReadRow

MAX_BYTES = 2_000_000
MAX_ROWS = 20_000
PREVIEW_ROWS = 300
PROFILES = ("yonder", "barclays", "barclays_pdf", "revolut_pdf")
SNAPSHOT_SOURCE = "statement"
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")
_UK = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})")

FORMAT_PREFIX = "format:"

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
    # What will happen to the file's balances when it will not record them all. Never a warning:
    # it does not stop or question the import.
    balance_note: str | None = None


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


class UnknownCsv(ImportFormatError):
    """A CSV no built-in profile reads and no single stored format claims: it needs a person to
    show Njord its columns (`formats` empty) or to say which bank's it is (several)."""

    def __init__(self, csv: AnyCsv, formats: list[ImportFormat]) -> None:
        super().__init__(
            "Njord does not know this bank's CSV yet"
            if not formats
            else "this file's columns match more than one bank; choose which one it is"
        )
        self.csv = csv
        self.formats = formats


def _format_ref(account: str) -> str:
    return account[:100]


def _stored_format(db: Session | None, csv: AnyCsv, format_id: int | None) -> ImportFormat:
    """The format that reads `csv`: the one asked for, or the only one stored for its header."""
    from njord.imports.any_csv import header_key
    from njord.imports.formats import formats_for

    key = header_key(csv.keys)
    if format_id is not None:
        found = db.get(ImportFormat, format_id) if db is not None else None
        if found is None:
            raise ImportFormatError("unknown format")
        if found.header_key != key:
            raise ImportFormatError(f"this file's columns are not {found.bank}'s")
        return found
    stored = formats_for(db, key) if db is not None else []
    if len(stored) != 1:
        raise UnknownCsv(csv, stored)
    return stored[0]


def _format_mapping(found: ImportFormat, csv: AnyCsv) -> Mapping:
    from njord.imports.formats import Mapping

    try:
        return Mapping.for_header(json.loads(found.mapping), csv.header)
    except ValueError:
        raise ImportFormatError(f"{found.bank}'s saved format no longer fits this file") from None


def _read_format_rows(csv: AnyCsv, mapping: Mapping) -> list[ReadRow]:
    from njord.imports.formats import read_rows

    try:
        return read_rows(csv, mapping)
    except ValueError:
        raise ImportFormatError("the saved format names a column this file does not have") from None


def _format_id(profile: str) -> int | None:
    """The id in a `format:<id>` profile; None for any other profile."""
    if not profile.startswith(FORMAT_PREFIX):
        return None
    number = profile[len(FORMAT_PREFIX) :]
    if not number.isdigit() or len(number) > 9:
        raise ImportFormatError("unknown format")
    return int(number)


def file_refs(
    data: bytes, db: Session | None = None, format_id: int | None = None
) -> tuple[str, list[str]]:
    """The profile of a CSV and the bank-account values its rows name (empty for Yonder).

    A CSV no built-in profile reads is looked up among the stored formats (`db`), or read with the
    one named by `format_id`; `UnknownCsv` when there is not exactly one.
    """
    if format_id is None:
        header, records, profile, csv_any = _open_csv(data)
        if profile == "yonder":
            return profile, []
        if profile is not None:
            refs = {
                row.file_account
                for row in (_parse(profile, header, line, rec, "GBP") for line, rec in records)
                if row.file_account
            }
            return profile, sorted(refs)
    else:
        csv_any = _any_csv(data)
    assert csv_any is not None
    found = _stored_format(db, csv_any, format_id)
    mapping = _format_mapping(found, csv_any)
    refs = {
        _format_ref(r.account) for r in _read_format_rows(csv_any, mapping) if r.account.strip()
    }
    return f"{FORMAT_PREFIX}{found.id}", sorted(refs)


def _any_csv(data: bytes) -> AnyCsv:
    from njord.imports.any_csv import read_any_csv

    return read_any_csv(data)


def _open_csv(data: bytes):
    """Read a CSV as a built-in profile if one matches (profile, header, records), else with the
    any-bank reader. Returns (header, records, profile, any_csv)."""
    unreadable: ImportFormatError | None = None
    try:
        header, records = _read(data)
        profile = detect_profile(header)
    except ImportFormatError as exc:
        header, records, profile, unreadable = [], [], None, exc
    if profile is not None:
        return header, records, profile, None
    csv_any = _any_csv(data)
    if unreadable is not None and detect_profile(csv_any.keys) is not None:
        # A Barclays or Yonder file the strict reader refused: say why, do not offer to map it.
        raise unreadable
    return header, records, None, csv_any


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
        # The problem, not the cell ("not a valid amount: '12.3x5'"): a row's message may reach a
        # file's summary, which never repeats what the file holds.
        return TxRow(line, "error", message=str(exc).split(": ", 1)[0], file_account=owner)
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


@dataclass(frozen=True)
class _FormatRead:
    """A CSV read through a stored format: what the balance step needs besides the rows."""

    bank: str
    mapping: Mapping
    rows: list[ReadRow]


def _format_rows(read: list[ReadRow]) -> list[TxRow]:
    return [
        TxRow(r.line, "error", message=r.error or "", file_account=_format_ref(r.account))
        if r.error is not None or r.posted_on is None or r.amount_minor is None
        else TxRow(
            r.line,
            "new",
            r.posted_on,
            r.amount_minor,
            r.description[:300],
            r.category[:80] if r.category else None,
            file_account=_format_ref(r.account),
        )
        for r in read
    ]


def _analyse(db: Session, data: bytes, account_id: int, profile: str, file_account: str | None):
    account = db.get(Account, account_id)
    if account is None:
        raise ImportFormatError("unknown account")
    chosen_format = _format_id(profile)
    if chosen_format is None and profile not in (*PROFILES, "auto"):
        raise ImportFormatError(f"unknown profile: {profile!r}")
    statement: Statement | None = None
    format_read: _FormatRead | None = None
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
        if chosen_format is not None:
            csv_profile, csv_any = None, _any_csv(data)
            header, records = [], []
        else:
            header, records, csv_profile, csv_any = _open_csv(data)
        if csv_profile is None:
            if chosen_format is None and profile != "auto":
                raise ImportFormatError("the header is not a Yonder or Barclays export")
            assert csv_any is not None
            found = _stored_format(db, csv_any, chosen_format)
            mapping = _format_mapping(found, csv_any)
            if mapping.currency != account.currency:
                raise ImportFormatError(
                    f"{found.bank}'s amounts are in {mapping.currency}; "
                    f"choose a {mapping.currency} account"
                )
            detected = f"{FORMAT_PREFIX}{found.id}"
            read = _read_format_rows(csv_any, mapping)
            format_read = _FormatRead(found.bank, mapping, read)
            parsed = _format_rows(read)
        else:
            detected = csv_profile
            if profile != "auto" and profile != detected:
                raise ImportFormatError(f"the file looks like a {detected} export, not {profile}")
            if detected == "yonder" and account.currency != "GBP":
                raise ImportFormatError("Yonder amounts are in GBP; choose a GBP account")
            parsed = [
                _parse(detected, header, line, rec, account.currency) for line, rec in records
            ]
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
    return account, detected, rows, file_accounts, needs_choice, statement, ref, format_read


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


@dataclass(frozen=True)
class FormatBalances:
    """The balances a file read through a format would record, and why not when it would not."""

    days: list[tuple[date, int]]  # (day, closing balance), every day but the file's newest
    reason: str | None = None  # why it records none: "this file has no balance column."


def _will_not_record(reason: str) -> str:
    """A preview's note: nothing is recorded yet, so it says what the import will do."""
    return f"Njord will not record balances from this file: {reason}"


def _not_recorded(reason: str) -> str:
    return f"Balances were not recorded: {reason}"


def _format_balances(
    account: Account, read: _FormatRead, file_account: str | None
) -> FormatBalances:
    """Each day's closing balance in the file except the newest day (an export made mid-day holds
    part of a day), when the file's own balances prove themselves and suit the account's kind."""
    from njord.imports.formats import balance_check

    mapping = read.mapping
    if mapping.balance is None:
        return FormatBalances([], "this file has no balance column.")
    owed_account = ACCOUNT_TYPES[account.type].kind == "liability"
    if mapping.balance_owed != owed_account:
        what = "money owed" if mapping.balance_owed else "money held"
        return FormatBalances(
            [],
            f"{read.bank}'s balance column is read as {what}, which does not suit this account.",
        )
    rows = [r for r in read.rows if file_account is None or _format_ref(r.account) == file_account]
    check = balance_check(rows, mapping.balance_owed)
    if check.state == "none":
        return FormatBalances([], "there are not enough rows to check them.")
    if check.state == "bad":
        return FormatBalances(
            [],
            f"{check.bad} {'row does' if check.bad == 1 else 'rows do'} not add up with the "
            "balance column.",
        )
    # The file's rows in time order: a file that runs newest first is read from its end.
    ordered = [r for r in rows if r.error is None and r.posted_on is not None]
    if check.newest_first:
        ordered.reverse()
    days = [r.posted_on for r in ordered]
    if any(later < earlier for earlier, later in zip(days, days[1:], strict=False)):
        return FormatBalances([], "the dates in this file are out of order.")
    # The last row of a day closes it, whatever its balance: a day whose last row has no balance
    # has no known close and is left out. The file's newest day may be part of a day, so it is too.
    last: dict[date, int | None] = {}
    for r in ordered:
        last[r.posted_on] = r.balance_minor
    newest = max(last, default=None)
    closing = {day: bal for day, bal in last.items() if bal is not None and day != newest}
    return FormatBalances(sorted(closing.items()))


def _conflict_note(days: list[date], *, done: bool) -> str | None:
    """What happens to the days whose balance disagrees with one already stored: they are
    skipped, the rest recorded. Days only, never amounts."""
    if not days:
        return None
    first = min(days).isoformat()
    if len(days) == 1:
        if done:
            return (
                f"The balance for {first} was not recorded: a different one is already stored "
                "for that day."
            )
        return (
            f"Njord will not record the balance for {first}: a different one is already stored "
            "for that day."
        )
    if done:
        return (
            f"The balances for {len(days)} days, the first {first}, were not recorded: "
            "different ones are already stored for those days."
        )
    return (
        f"Njord will not record the balances for {len(days)} days, the first {first}: "
        "different ones are already stored for those days."
    )


def _balance_conflicts(db: Session, account_id: int, days: list[tuple[date, int]]) -> list[date]:
    """The days whose balance disagrees with a real one already stored."""
    stored: dict[date, set[int]] = {}
    for as_of, amount in db.execute(
        select(BalanceSnapshot.as_of, BalanceSnapshot.amount_minor).where(
            BalanceSnapshot.account_id == account_id,
            BalanceSnapshot.as_of.in_([day for day, _ in days]),
            BalanceSnapshot.source.not_in((ESTIMATE_SOURCE, MARKET_SOURCE)),
        )
    ):
        stored.setdefault(as_of, set()).add(amount)
    return [day for day, amount in days if stored.get(day) and stored[day] != {amount}]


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
    account, detected, rows, file_accounts, needs_choice, statement, _, format_read = _analyse(
        db, data, account_id, profile, file_account
    )
    warnings = _overlap_warnings(db, account_id, detected, rows)
    note = None
    if format_read is not None and not needs_choice:
        balances = _format_balances(account, format_read, file_account)
        note = (
            _will_not_record(balances.reason)
            if balances.reason
            else _conflict_note(_balance_conflicts(db, account_id, balances.days), done=False)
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
        warnings,
        note,
    )


@dataclass(frozen=True)
class Committed:
    batch: ImportBatch
    added: int
    # The balances this import recorded: a statement's, or a running balance column's. Undoing
    # the import removes exactly these.
    balances_recorded: int = 0
    balance_note: str | None = None  # why some or all of its balances were not recorded


def commit(
    db: Session,
    data: bytes,
    account_id: int,
    profile: str,
    actor_user_id: int | None,
    file_account: str | None = None,
    file_name: str | None = None,
) -> tuple[ImportBatch, int]:
    done = commit_detailed(db, data, account_id, profile, actor_user_id, file_account, file_name)
    return done.batch, done.added


def _record_balance(db: Session, account_id: int, when: date, amount: int, batch_id: int) -> bool:
    """Record one of a file's balances; True when this import recorded it (a day already stored
    with the same balance is not recorded again). Raises SnapshotConflict for a different one."""
    had = set(
        db.scalars(
            select(BalanceSnapshot.id).where(
                BalanceSnapshot.account_id == account_id, BalanceSnapshot.as_of == when
            )
        )
    )
    return add_snapshot(db, account_id, when, amount, SNAPSHOT_SOURCE, batch_id).id not in had


def commit_detailed(
    db: Session,
    data: bytes,
    account_id: int,
    profile: str,
    actor_user_id: int | None,
    file_account: str | None = None,
    file_name: str | None = None,
) -> Committed:
    """`commit`, also saying how many balances it recorded, and why not when a file read through
    a saved format recorded fewer than it gives."""
    account, detected, rows, _, needs_choice, statement, ref, format_read = _analyse(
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
    recorded = 0
    if statement is not None:
        # The statement's end balance is a fact about the account: record it as a snapshot. A
        # different value already stored for that date blocks the import.
        try:
            # The closing balance, real balances the file gives along the way, and the start
            # balance as the previous day's end balance: it gives a month with no earlier
            # statement its opening figure, and a break in the chain blocks the import.
            for when, amount in statement_balances(statement):
                recorded += _record_balance(db, account.id, when, amount, batch.id)
        except SnapshotConflict as exc:
            raise ImportBlocked(str(exc)) from None
    if ref:
        # The reference the file names, and the one it gave the account if it had none: undo
        # takes back a reference no standing import of the account names.
        batch.file_ref = ref
        if account.source_ref is None:
            account.source_ref = batch.ref_set = ref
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
    note = None
    if format_read is not None:
        balances = _format_balances(account, format_read, file_account)
        note = _not_recorded(balances.reason) if balances.reason else None
        skipped: list[date] = []
        for when, amount in balances.days:
            # A balance that disagrees with a stored one skips that day; it never blocks the file.
            try:
                recorded += _record_balance(db, account.id, when, amount, batch.id)
            except SnapshotConflict:
                skipped.append(when)
        note = note or _conflict_note(skipped, done=True)
    apply_rules(db, account.id)  # new payments to a payee the owner already named
    record_audit(
        db, actor_user_id, "import.transactions", f"account:{account.id}", {"rows": len(new_rows)}
    )
    return Committed(batch, len(new_rows), recorded, note)
