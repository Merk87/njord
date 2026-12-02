"""Household settings: the general (reporting) currency, and fetching the rates it needs."""

from datetime import date

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from njord.api.deps import AuthContext, auth, csrf_protected, get_db
from njord.fx.fetch import missing_rates
from njord.fx.fetch import refresh as refresh_rates
from njord.security.audit import record_audit
from njord.setup import set_reporting_currency

router = APIRouter(tags=["settings"])


class CurrencyIn(BaseModel):
    currency: str = Field(min_length=3, max_length=3)


def _state(request: Request, db: Session) -> dict:
    currency = request.app.state.settings.reporting_currency
    return {"currency": currency, "missing": missing_rates(db, currency)}


@router.get("/settings/currency")
def general_currency(
    request: Request, _: AuthContext = Depends(auth), db: Session = Depends(get_db)
):
    return _state(request, db)


@router.put("/settings/currency")
def change_general_currency(
    body: CurrencyIn,
    request: Request,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    currency = body.currency.upper()
    set_reporting_currency(db, currency)
    record_audit(db, ctx.user.id, "settings.currency", currency)
    db.commit()
    request.app.state.settings.reporting_currency = currency
    return _state(request, db)


@router.post("/fx-rates/fetch")
def fetch_rates(
    request: Request, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    """Fetch, now, every past rate the general currency needs (only currency pairs and dates
    leave this machine)."""
    state = request.app.state
    result = refresh_rates(db, date.today(), state.fx_get, state.settings.reporting_currency)
    record_audit(db, ctx.user.id, "fx.fetch", "", {"added": result.added})
    db.commit()
    return {"added": result.added, "errors": result.errors}
