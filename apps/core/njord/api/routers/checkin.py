from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.accounts.service import AccountError
from njord.accounts.types import ACCOUNT_TYPES
from njord.api.deps import AuthContext, auth, csrf_protected, get_db
from njord.ledger.snapshots import ESTIMATE_SOURCE, MARKET_SOURCE, SnapshotConflict, add_snapshot
from njord.models import Account, BalanceSnapshot, Institution
from njord.money import parse_typed_amount
from njord.security.audit import record_audit

router = APIRouter(prefix="/checkin", tags=["checkin"])
MAX_ENTRIES = 200


class EntryIn(BaseModel):
    account_id: int
    amount: str = Field(max_length=40)


class CheckinIn(BaseModel):
    as_of: date
    entries: list[EntryIn] = Field(max_length=MAX_ENTRIES)


@router.get("")
def checkin(as_of: date, _: AuthContext = Depends(auth), db: Session = Depends(get_db)):
    rows = db.execute(
        select(Account, Institution.name)
        .join(Institution, Institution.id == Account.institution_id)
        .where(Account.status == "active")
        .order_by(Institution.name, Account.name)
    ).all()
    out = []
    for account, institution in rows:
        latest = db.scalar(
            select(BalanceSnapshot)
            .where(BalanceSnapshot.account_id == account.id, BalanceSnapshot.as_of <= as_of)
            .order_by(BalanceSnapshot.as_of.desc(), BalanceSnapshot.id.desc())
            .limit(1)
        )
        out.append(
            {
                "account_id": account.id,
                "name": account.name,
                "institution": institution,
                "type": account.type,
                "kind": ACCOUNT_TYPES[account.type].kind,
                "currency": account.currency,
                "last_minor": latest.amount_minor if latest else None,
                "last_as_of": latest.as_of if latest else None,
                "last_source": latest.source if latest else None,
                "recorded_for_date": bool(latest and latest.as_of == as_of),
            }
        )
    return out


@router.post("")
def submit(
    body: CheckinIn, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    parsed: list[tuple[int, int]] = []
    for entry in body.entries:
        if not entry.amount.strip():
            continue
        account = db.get(Account, entry.account_id)
        if account is None:
            raise AccountError("unknown account")
        parsed.append((account.id, parse_typed_amount(entry.amount, account.currency)))
    saved = unchanged = 0
    try:
        for account_id, amount in parsed:
            existed = db.scalar(
                select(BalanceSnapshot.id).where(
                    BalanceSnapshot.account_id == account_id,
                    BalanceSnapshot.as_of == body.as_of,
                    BalanceSnapshot.source.not_in((ESTIMATE_SOURCE, MARKET_SOURCE)),
                )
            )
            add_snapshot(db, account_id, body.as_of, amount, "manual")
            if existed:
                unchanged += 1
            else:
                saved += 1
        record_audit(db, ctx.user.id, "checkin.submit", "", {"count": saved})
        db.commit()
    except SnapshotConflict:
        db.rollback()
        raise
    return {"saved": saved, "unchanged": unchanged}
