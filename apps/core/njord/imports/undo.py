"""Listing an account's imports and undoing one.

Undo removes what a file brought (its payments and balances) and keeps the batch, marked undone, so
the account's history still shows it and the same file can be imported again: the batch gives up
its file digest for that.
"""

import json
import re

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from njord.dates import utc_now
from njord.imports.snapshot_csv import PARSER as SNAPSHOT_PARSER
from njord.models import (
    AuditEvent,
    BalanceSnapshot,
    BankTransaction,
    ImportBatch,
    ImportFormat,
)
from njord.security.audit import record_audit

KINDS = {
    "tx_barclays": "Barclays CSV",
    "tx_barclays_pdf": "Barclays statement",
    "tx_revolut_pdf": "Revolut statement",
    "tx_yonder": "Yonder CSV",
}
FORMAT_PARSER = re.compile(r"^tx_format:(\d+)(?:/\d+)?$")


class AlreadyUndone(Exception):
    pass


def _kind(parser: str, banks: dict[int, str]) -> str:
    """What to call an import, from the parser that read it ("tx_barclays/1" and the like)."""
    name = parser.split("/", 1)[0]
    if parser == SNAPSHOT_PARSER:
        return "Balances CSV"
    if name in KINDS:
        return KINDS[name]
    found = FORMAT_PARSER.match(parser)
    if found:
        bank = banks.get(int(found.group(1)))
        return f"{bank} CSV" if bank else "CSV"
    return "Import"


def _removed_counts(db: Session, batch_ids: list[int]) -> dict[int, tuple[int, int]]:
    """What each undone batch took away, as its audit event recorded it."""
    if not batch_ids:
        return {}
    events = db.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.action == "import.undo",
            AuditEvent.target.in_([f"import_batch:{i}" for i in batch_ids]),
        )
        .order_by(AuditEvent.id)
    )
    found: dict[int, tuple[int, int]] = {}
    for event in events:
        detail = json.loads(event.detail_json)
        found[int(event.target.split(":", 1)[1])] = (
            int(detail.get("transactions", 0)),
            int(detail.get("balances", 0)),
        )
    return found


def list_imports(db: Session, account_id: int) -> list[dict]:
    """The account's imports, newest first, undone ones included."""
    batches = list(
        db.scalars(
            select(ImportBatch)
            .where(ImportBatch.account_id == account_id)
            .order_by(ImportBatch.created_at.desc(), ImportBatch.id.desc())
        )
    )
    ids = [b.id for b in batches]
    tx = {
        batch_id: (n, first, last)
        for batch_id, n, first, last in db.execute(
            select(
                BankTransaction.import_batch_id,
                func.count(),
                func.min(BankTransaction.posted_on),
                func.max(BankTransaction.posted_on),
            )
            .where(BankTransaction.import_batch_id.in_(ids))
            .group_by(BankTransaction.import_batch_id)
        )
    }
    snaps = {
        batch_id: (n, first, last)
        for batch_id, n, first, last in db.execute(
            select(
                BalanceSnapshot.import_batch_id,
                func.count(),
                func.min(BalanceSnapshot.as_of),
                func.max(BalanceSnapshot.as_of),
            )
            .where(BalanceSnapshot.import_batch_id.in_(ids))
            .group_by(BalanceSnapshot.import_batch_id)
        )
    }
    banks = dict(db.execute(select(ImportFormat.id, ImportFormat.bank)).all())
    removed = _removed_counts(db, [b.id for b in batches if b.status == "undone"])
    out = []
    for batch in batches:
        if batch.status == "undone":
            transactions, balances = removed.get(batch.id, (batch.row_count, 0))
            start = end = None
        else:
            transactions, first, last = tx.get(batch.id, (0, None, None))
            balances, s_first, s_last = snaps.get(batch.id, (0, None, None))
            # The period is the payments' dates; a file of balances only has theirs.
            start, end = (first, last) if transactions else (s_first, s_last)
        out.append(
            {
                "batch_id": batch.id,
                "created_at": batch.created_at,
                "kind": _kind(batch.parser, banks),
                "period_start": start,
                "period_end": end,
                "transactions": transactions,
                "balances": balances,
                "undone_at": batch.undone_at,
                "file_name": batch.file_name,
            }
        )
    return out


def undo_import(db: Session, batch_id: int, actor: int | None) -> tuple[int, int]:
    """Remove the batch's payments and balances and mark it undone. Returns how many of each.

    Raises LookupError for an unknown batch and AlreadyUndone for one already undone. The caller
    commits; nothing is written until then."""
    batch = db.get(ImportBatch, batch_id)
    if batch is None:
        raise LookupError(batch_id)
    if batch.status == "undone":
        raise AlreadyUndone(batch_id)
    transactions = db.execute(
        delete(BankTransaction).where(BankTransaction.import_batch_id == batch_id)
    ).rowcount
    balances = db.execute(
        delete(BalanceSnapshot).where(BalanceSnapshot.import_batch_id == batch_id)
    ).rowcount
    batch.status = "undone"
    batch.undone_at = utc_now()
    # The digest is what stops a file being imported twice: freeing it lets this file come back.
    batch.file_sha256 = f"undone:{batch.id}:{batch.file_sha256}"[:64]
    db.flush()
    record_audit(
        db,
        actor,
        "import.undo",
        f"import_batch:{batch_id}",
        {"batch": batch_id, "transactions": transactions, "balances": balances},
    )
    return transactions, balances
