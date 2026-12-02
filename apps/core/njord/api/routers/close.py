from datetime import date

from fastapi import APIRouter, Depends, Query, Request
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from njord.api.deps import AuthContext, auth, csrf_protected, get_db
from njord.close import service
from njord.security.audit import record_audit

router = APIRouter(prefix="/close", tags=["close"])


class MonthCloseIn(BaseModel):
    month: str = Field(min_length=7, max_length=7)


def _currency(request: Request) -> str:
    return request.app.state.settings.reporting_currency


@router.get("/status")
def close_status(
    request: Request,
    month: str | None = Query(default=None, min_length=7, max_length=7),
    _: AuthContext = Depends(auth),
    db: Session = Depends(get_db),
):
    """What is still missing to close a month (by default the newest month that has ended)."""
    chosen = service.parse_month(month) if month else service.default_month(date.today())
    return jsonable_encoder(service.status(db, chosen, _currency(request)))


@router.post("")
def close_month(
    request: Request,
    body: MonthCloseIn,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    """Mark a month closed, whatever is still missing; closing it again changes nothing."""
    month = service.parse_month(body.month)
    service.close(db, month, date.today(), ctx.user.id)
    record_audit(db, ctx.user.id, "month.close", f"month:{body.month}")
    db.commit()
    return jsonable_encoder(service.status(db, month, _currency(request)))
