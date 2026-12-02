from datetime import date

from fastapi import APIRouter, Depends, Query
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from njord.api.deps import AuthContext, auth, csrf_protected, get_db
from njord.money import parse_amount
from njord.planner import service
from njord.security.audit import record_audit

router = APIRouter(prefix="/planner", tags=["planner"])


class BufferIn(BaseModel):
    buffer: str = Field(max_length=20)


class ItemIn(BaseModel):
    account_id: int
    key: str = Field(max_length=120)
    ignored: bool | None = None
    amount: str | None = Field(default=None, max_length=20)  # an empty string clears the override
    day: int | None = Field(default=None, ge=1, le=31)
    label: str | None = Field(default=None, max_length=80)  # a blank one restores the detected name


@router.get("")
def get_plan(
    as_of: date | None = None,
    days: int = Query(default=31, ge=7, le=92),
    _: AuthContext = Depends(auth),
    db: Session = Depends(get_db),
):
    return jsonable_encoder(service.build(db, as_of or date.today(), days))


@router.put("/buffers/{account_id}")
def put_buffer(
    account_id: int,
    body: BufferIn,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    service.set_buffer(db, account_id, parse_amount(body.buffer, "GBP"))
    record_audit(db, ctx.user.id, "planner.buffer", f"account:{account_id}")
    db.commit()
    return {"account_id": account_id}


@router.put("/items")
def put_item(
    body: ItemIn, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    clear = body.amount is not None and not body.amount.strip()
    amount = None if clear or body.amount is None else parse_amount(body.amount, "GBP")
    service.set_item(
        db, body.account_id, body.key, body.ignored, amount, body.day, clear, body.label
    )
    record_audit(db, ctx.user.id, "planner.item", f"account:{body.account_id}")
    db.commit()
    return {"ok": True}
