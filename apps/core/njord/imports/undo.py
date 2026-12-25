"""Listing an account's imports and undoing one.

Undo removes what a file brought (its payments and balances) and keeps the batch, marked undone, so
the account's history still shows it and the same file can be imported again: the batch gives up
its file digest for that.
"""

import json
import re

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from njord.dates import utc_now
from njord.imports.snapshot_csv import PARSER as SNAPSHOT_PARSER
from njord.models import (
    Account,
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
    "demo": "Example statement",  # the public demo's household, as if from its statements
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


def _undo_events(db: Session) -> dict[int, dict]:
    """What each undone batch took away and which accounts it touched, as its audit event
    recorded it (the batch itself has no rows left to say)."""
    found: dict[int, dict] = {}
    for event in db.scalars(
        select(AuditEvent).where(AuditEvent.action == "import.undo").order_by(AuditEvent.id)
    ):
        found[int(event.target.split(":", 1)[1])] = json.loads(event.detail_json)
    return found


def list_imports(db: Session, account_id: int) -> list[dict]:
    """The account's imports, newest first, undone ones included.

    A batch belongs to the account when it remembers it, or when it still holds one of the
    account's payments or balances (a balances file of several accounts remembers none). Counts
    are for the whole batch, what undoing it removes; `accounts` names every account it touched."""
    events = _undo_events(db)
    # An undone file of several accounts has no rows and no single account left: its undo event
    # remembers the accounts it touched.
    undone_here = [i for i, d in events.items() if account_id in d.get("accounts", [])]
    batches = list(
        db.scalars(
            select(ImportBatch)
            .where(
                or_(
                    ImportBatch.account_id == account_id,
                    ImportBatch.id.in_(undone_here),
                    ImportBatch.id.in_(
                        select(BankTransaction.import_batch_id).where(
                            BankTransaction.account_id == account_id
                        )
                    ),
                    ImportBatch.id.in_(
                        select(BalanceSnapshot.import_batch_id).where(
                            BalanceSnapshot.account_id == account_id
                        )
                    ),
                )
            )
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
    touched: dict[int, set[int]] = {i: set() for i in ids}
    for model in (BankTransaction, BalanceSnapshot):
        for batch_id, touched_id in db.execute(
            select(model.import_batch_id, model.account_id)
            .where(model.import_batch_id.in_(ids))
            .distinct()
        ):
            touched[batch_id].add(touched_id)
    for batch in batches:
        if batch.account_id is not None:
            touched[batch.id].add(batch.account_id)
        touched[batch.id].update(events.get(batch.id, {}).get("accounts", []))
    names = dict(
        db.execute(
            select(Account.id, Account.name).where(
                Account.id.in_({a for found in touched.values() for a in found})
            )
        ).all()
    )
    banks = dict(db.execute(select(ImportFormat.id, ImportFormat.bank)).all())
    out = []
    for batch in batches:
        if batch.status == "undone":
            gone = events.get(batch.id)
            transactions, balances = (
                (int(gone.get("transactions", 0)), int(gone.get("balances", 0)))
                if gone
                else (batch.row_count, 0)
            )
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
                "accounts": sorted(names[a] for a in touched[batch.id] if a in names),
                # Read through a saved format: wrong columns are mapped again after undoing it.
                "format": FORMAT_PARSER.match(batch.parser) is not None,
            }
        )
    return out


def _take_back_ref(db: Session, account_id: int | None) -> None:
    """Clear the bank reference an import gave the account once no standing import names it.

    A file put in the wrong account gave that account its reference, and later files naming it
    would go there by themselves: undone, the file asks again. An import that named no reference
    (a CSV with no account column, a balances file) does not keep it. A reference the account was
    made with, or one an import gave before batches remembered it, was given by no batch: it stays.
    """
    account = db.get(Account, account_id) if account_id is not None else None
    if account is None or account.source_ref is None:
        return
    given = db.scalar(
        select(ImportBatch.id)
        .where(
            ImportBatch.account_id == account.id,
            ImportBatch.status == "undone",
            ImportBatch.ref_set == account.source_ref,
        )
        .limit(1)
    )
    if given is None:
        return
    named = db.scalar(
        select(ImportBatch.id)
        .where(
            ImportBatch.status != "undone",
            ImportBatch.file_ref == account.source_ref,
            or_(
                ImportBatch.account_id == account.id,
                ImportBatch.id.in_(
                    select(BankTransaction.import_batch_id).where(
                        BankTransaction.account_id == account.id
                    )
                ),
            ),
        )
        .limit(1)
    )
    if named is None:
        account.source_ref = None


def undo_import(db: Session, batch_id: int, actor: int | None) -> tuple[int, int]:
    """Remove the batch's payments and balances and mark it undone. Returns how many of each.

    Raises LookupError for an unknown batch and AlreadyUndone for one already undone. The caller
    commits; nothing is written until then."""
    batch = db.get(ImportBatch, batch_id)
    if batch is None:
        raise LookupError(batch_id)
    if batch.status == "undone":
        raise AlreadyUndone(batch_id)
    touched = sorted(
        set(
            db.scalars(
                select(BankTransaction.account_id).where(
                    BankTransaction.import_batch_id == batch_id
                )
            )
        )
        | set(
            db.scalars(
                select(BalanceSnapshot.account_id).where(
                    BalanceSnapshot.import_batch_id == batch_id
                )
            )
        )
        | ({batch.account_id} if batch.account_id is not None else set())
    )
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
    _take_back_ref(db, batch.account_id)
    record_audit(
        db,
        actor,
        "import.undo",
        f"import_batch:{batch_id}",
        {
            "batch": batch_id,
            "transactions": transactions,
            "balances": balances,
            "accounts": touched,
        },
    )
    return transactions, balances
