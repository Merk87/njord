"""CSV import of balance snapshots: preview first, commit only when every row is clean.

Format: header `account,as_of,amount[,currency]`. `as_of` is YYYY-MM-DD or DD/MM/YYYY.
`account` is an account name, or `Institution / Account` when names clash.
"""

import csv
import hashlib
import io
import re
from dataclasses import dataclass
from datetime import date
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.accounts.types import ACCOUNT_TYPES
from njord.ledger.snapshots import ESTIMATE_SOURCE, MARKET_SOURCE
from njord.models import Account, BalanceSnapshot, ImportBatch, Institution
from njord.money import AmountError, parse_amount
from njord.security.audit import record_audit

SOURCE = "csv"
PARSER = "snapshot_csv/1"
MAX_BYTES = 1_000_000
MAX_ROWS = 5000

Status = Literal["new", "unchanged", "conflict", "error"]


class ImportFormatError(ValueError):
    pass


MAX_FILE_NAME = 255


def base_name(name: str | None) -> str | None:
    """A file's name as an upload gives it, without any folder, at most 255 characters."""
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    return base[:MAX_FILE_NAME] or None


class ImportBlocked(Exception):
    pass


@dataclass(frozen=True)
class PreviewRow:
    line: int
    account_name: str
    as_of: date | None
    amount_minor: int | None
    currency: str | None
    status: Status
    message: str = ""
    account_id: int | None = None


@dataclass(frozen=True)
class ImportPreview:
    file_sha256: str
    rows: list[PreviewRow]
    can_commit: bool


_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_UK = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")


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


def _read(data: bytes) -> tuple[list[dict[str, str | None]], list[int]]:
    if len(data) > MAX_BYTES:
        raise ImportFormatError("file is too large")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ImportFormatError("file is not valid UTF-8") from None
    text = text.replace("\r\n", "\n").replace("\r", "\n")  # old Mac Excel exports use bare CR
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ImportFormatError("file is empty")
    reader.fieldnames = [(name or "").strip().lower() for name in reader.fieldnames]
    if not {"account", "as_of", "amount"} <= set(reader.fieldnames):
        raise ImportFormatError("header must include account, as_of and amount")
    rows: list[dict[str, str | None]] = []
    lines: list[int] = []
    try:
        for row in reader:
            rows.append(row)
            lines.append(reader.line_num)
            if len(rows) > MAX_ROWS:
                raise ImportFormatError(f"too many rows (maximum {MAX_ROWS})")
    except csv.Error:
        raise ImportFormatError("the file is not a readable CSV") from None
    return rows, lines


class _AccountIndex:
    def __init__(self, s: Session):
        institutions = {i.id: i.name for i in s.scalars(select(Institution))}
        self.by_name: dict[str, list[Account]] = {}
        self.by_full: dict[str, Account] = {}
        for account in s.scalars(select(Account)):
            self.by_name.setdefault(account.name.strip().lower(), []).append(account)
            full = f"{institutions[account.institution_id]} / {account.name}".lower()
            self.by_full[full] = account

    def find(self, text: str) -> tuple[Account | None, str]:
        key = " ".join(text.split()).lower()
        if not key:
            return None, "missing account"
        if " / " in key and key in self.by_full:
            return self.by_full[key], ""
        matches = self.by_name.get(key, [])
        if len(matches) == 1:
            return matches[0], ""
        if len(matches) > 1:
            return None, "ambiguous account name; use 'Institution / Account'"
        return None, "unknown account"


def preview(s: Session, file_bytes: bytes, source: str = SOURCE) -> ImportPreview:
    raw_rows, lines = _read(file_bytes)
    index = _AccountIndex(s)
    parsed: list[PreviewRow] = []
    for raw, line in zip(raw_rows, lines, strict=True):
        name = (raw.get("account") or "").strip()
        date_text = (raw.get("as_of") or "").strip()
        amount_text = (raw.get("amount") or "").strip()
        currency_text = (raw.get("currency") or "").strip().upper()
        if not (name or date_text or amount_text or currency_text or raw.get(None)):
            continue

        def bad(message: str, _line=line, _name=name) -> PreviewRow:
            return PreviewRow(_line, _name, None, None, None, "error", message)

        if raw.get(None):  # more fields than header columns, e.g. an unquoted "1,234.50"
            parsed.append(bad("too many columns (quote amounts that contain commas)"))
            continue
        account, problem = index.find(name)
        if account is None:
            parsed.append(bad(problem))
            continue
        as_of = _parse_date(date_text)
        if as_of is None:
            parsed.append(bad("invalid date (use YYYY-MM-DD or DD/MM/YYYY)"))
            continue
        try:
            amount = parse_amount(amount_text, account.currency)
        except AmountError:
            parsed.append(bad(f"invalid amount for {account.currency}"))
            continue
        if currency_text and currency_text != account.currency:
            parsed.append(
                bad(f"currency {currency_text} does not match account ({account.currency})")
            )
            continue
        note = ""
        if ACCOUNT_TYPES[account.type].kind == "liability" and amount < 0:
            note = (
                "negative amount on a liability is recorded as in credit (a refund or "
                "overpayment); enter money you owe as a positive number"
            )
        parsed.append(
            PreviewRow(line, name, as_of, amount, account.currency, "new", note, account.id)
        )

    seen: dict[tuple[int, date], set[int]] = {}
    for row in parsed:
        if row.status == "new":
            seen.setdefault((row.account_id, row.as_of), set()).add(row.amount_minor)
    existing: dict[tuple[int, date], list[tuple[str, int]]] = {}
    # Every real source counts: none may be silently overridden. A reconstruction (an estimate or
    # a value worked out from a share price) is exactly what a real balance is meant to replace.
    for snap in s.scalars(
        select(BalanceSnapshot).where(
            BalanceSnapshot.source.not_in((ESTIMATE_SOURCE, MARKET_SOURCE))
        )
    ):
        existing.setdefault((snap.account_id, snap.as_of), []).append(
            (snap.source, snap.amount_minor)
        )
    first_seen: set[tuple[int, date]] = set()
    final: list[PreviewRow] = []
    for row in parsed:
        if row.status != "new":
            final.append(row)
            continue
        key = (row.account_id, row.as_of)
        if len(seen[key]) > 1:
            final.append(_with(row, "conflict", "same account and date with different amounts"))
        else:
            others = existing.get(key, [])
            differing = next((src for src, amount in others if amount != row.amount_minor), None)
            if differing is not None:
                message = f"a different amount is already recorded ({differing})"
                final.append(_with(row, "conflict", message))
            elif others or key in first_seen:
                final.append(_with(row, "unchanged", "already recorded"))
            else:
                final.append(row)
        first_seen.add(key)
    ok = bool(final) and all(r.status in ("new", "unchanged") for r in final)
    return ImportPreview(hashlib.sha256(file_bytes).hexdigest(), final, ok)


def _with(row: PreviewRow, status: Status, message: str) -> PreviewRow:
    return PreviewRow(
        row.line,
        row.account_name,
        row.as_of,
        row.amount_minor,
        row.currency,
        status,
        message,
        row.account_id,
    )


def commit(
    s: Session, file_bytes: bytes, actor_user_id: int | None, file_name: str | None = None
) -> ImportBatch:
    from njord.ledger.snapshots import add_snapshot

    prev = preview(s, file_bytes)
    if not prev.can_commit:
        raise ImportBlocked("the import has rows that need fixing")
    batch = s.scalar(select(ImportBatch).where(ImportBatch.file_sha256 == prev.file_sha256))
    new_rows = [r for r in prev.rows if r.status == "new"]
    if batch is not None and not new_rows:
        return batch  # same file again and nothing missing: an idempotent no-op
    # The batch remembers its account when all the file's balances belong to one.
    file_accounts = sorted({r.account_id for r in prev.rows if r.account_id is not None})
    if batch is None:  # a known file whose rows were deleted reuses its batch and restores them
        batch = ImportBatch(
            file_sha256=prev.file_sha256,
            parser=PARSER,
            row_count=len(prev.rows),
            actor_user_id=actor_user_id,
            account_id=file_accounts[0] if len(file_accounts) == 1 else None,
            file_name=base_name(file_name),
        )
        s.add(batch)
        s.flush()
    for row in new_rows:
        add_snapshot(s, row.account_id, row.as_of, row.amount_minor, SOURCE, batch.id)
    record_audit(
        s,
        actor_user_id,
        "import.commit",
        f"import_batch:{batch.id}",
        {"rows": len(prev.rows), "new": len(new_rows), "file": prev.file_sha256[:12]},
    )
    return batch
