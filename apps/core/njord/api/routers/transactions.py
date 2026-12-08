from dataclasses import asdict
from datetime import date

from fastapi import APIRouter, Depends, Query, Request, UploadFile
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from njord.api.deps import AuthContext, auth, csrf_protected, get_db
from njord.api.uploads import read_upload
from njord.imports import transactions as tx_import
from njord.imports.snapshot_csv import ImportFormatError
from njord.ledger.snapshots import NotFound
from njord.models import Account, BankTransaction
from njord.reporting.payees import payee
from njord.reporting.spending import spending_report
from njord.security.audit import record_audit

router = APIRouter(tags=["transactions"])


@router.post("/imports/transactions/preview")
def preview(
    file: UploadFile,
    account_id: int,
    profile: str = "auto",
    file_account: str | None = Query(default=None, max_length=100),
    _: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    return jsonable_encoder(
        asdict(
            tx_import.preview(
                db, read_upload(file, tx_import.MAX_BYTES), account_id, profile, file_account
            )
        )
    )


@router.post("/imports/transactions/commit")
def commit(
    file: UploadFile,
    account_id: int,
    profile: str = "auto",
    file_account: str | None = Query(default=None, max_length=100),
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    batch, added = tx_import.commit(
        db,
        read_upload(file, tx_import.MAX_BYTES),
        account_id,
        profile,
        ctx.user.id,
        file_account,
        file.filename,
    )
    db.commit()
    return {"batch_id": batch.id, "added": added}


class TxPatch(BaseModel):
    excluded: bool | None = None
    category: str | None = Field(default=None, max_length=80)


def _month_range(month: str) -> tuple[date, date]:
    """The first day of a YYYY-MM month and the first day of the next."""
    year, mon = int(month[:4]), int(month[5:])
    if not 1 <= mon <= 12:
        raise ImportFormatError("month must be YYYY-MM")
    return date(year, mon, 1), date(year + mon // 12, mon % 12 + 1, 1)


@router.get("/transactions")
def list_transactions(
    account_id: int | None = None,
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    q: str | None = Query(default=None, min_length=1, max_length=100),
    category: str | None = Query(default=None, min_length=1, max_length=80),
    needs_category: bool = False,
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    _: AuthContext = Depends(auth),
    db: Session = Depends(get_db),
):
    """Transactions, newest first. `q` finds text in the description or the payee name (any
    case), `category` is an exact category, and `needs_category` keeps the payments that have
    no category and are not left out. `total` counts everything the filters match."""
    conditions = []
    if account_id is not None:
        conditions.append(BankTransaction.account_id == account_id)
    if month:
        first, after = _month_range(month)
        conditions += [BankTransaction.posted_on >= first, BankTransaction.posted_on < after]
    if category is not None:
        conditions.append(BankTransaction.category == category)
    if needs_category:
        conditions += [BankTransaction.category.is_(None), BankTransaction.excluded.is_(False)]
    query = (
        select(BankTransaction)
        .where(*conditions)
        .order_by(BankTransaction.posted_on.desc(), BankTransaction.id.desc())
    )
    if q is None:
        total = db.scalar(select(func.count()).select_from(BankTransaction).where(*conditions))
        rows = list(db.scalars(query.limit(limit).offset(offset)))
    else:
        # The payee name is worked out from the description, so the text search runs here.
        wanted = q.casefold()
        matched = [
            t
            for t in db.scalars(query)
            if wanted in t.description.casefold() or wanted in payee(t.description).casefold()
        ]
        total = len(matched)
        rows = matched[offset : offset + limit]
    names = {row[0]: row[1] for row in db.execute(select(Account.id, Account.name))}
    return {
        "total": total,
        "items": [
            {
                "id": t.id,
                "account_id": t.account_id,
                "account_name": names.get(t.account_id, ""),
                "posted_on": t.posted_on,
                "amount_minor": t.amount_minor,
                "currency": t.currency,
                "description": t.description,
                "payee": payee(t.description),
                "category": t.category,
                "excluded": t.excluded,
            }
            for t in rows
        ],
    }


@router.put("/transactions/{transaction_id}")
def patch_transaction(
    transaction_id: int,
    body: TxPatch,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    row = db.get(BankTransaction, transaction_id)
    if row is None:
        raise NotFound("no such transaction")
    if body.excluded is not None:
        row.excluded = body.excluded
    if body.category is not None:
        row.category = body.category.strip() or None
        row.rule_applied = False  # chosen by the owner: a rule must not move it
    record_audit(db, ctx.user.id, "transaction.update", f"transaction:{transaction_id}")
    db.commit()
    return {"id": row.id, "excluded": row.excluded, "category": row.category}


@router.get("/reports/spending")
def spending(
    request: Request,
    months: int = Query(default=12, ge=1, le=60),
    end: date | None = None,
    view: str = Query(default="household", min_length=1, max_length=40),
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    _: AuthContext = Depends(auth),
    db: Session = Depends(get_db),
):
    """Income and spending by month and category; `against_usual` compares one month (`month`,
    by default the newest complete one at or before `end`) with its usual per category."""
    chosen = _month_range(month)[0] if month else None
    return jsonable_encoder(
        spending_report(
            db,
            end or date.today(),
            months,
            request.app.state.settings.reporting_currency,
            view,
            chosen,
        )
    )
