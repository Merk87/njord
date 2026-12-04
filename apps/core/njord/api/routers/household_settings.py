"""Household settings: the general (reporting) currency, and fetching the rates it needs."""

from datetime import date

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from njord.api.deps import AuthContext, auth, csrf_protected, get_db
from njord.fx.fetch import missing_rates
from njord.fx.fetch import refresh as refresh_rates
from njord.fx.schedule import automatic_fetching, set_automatic_fetching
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


class FetchingIn(BaseModel):
    automatic: bool


@router.get("/settings/fetching")
def fetching(request: Request, _: AuthContext = Depends(auth), db: Session = Depends(get_db)):
    default = request.app.state.settings.fx_auto_fetch
    return {"automatic": automatic_fetching(db, default)}


@router.put("/settings/fetching")
def set_fetching(
    body: FetchingIn,
    request: Request,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    """Fetch rates and share prices in the background, or only when asked (share prices send the
    household's tickers to Yahoo)."""
    set_automatic_fetching(db, body.automatic)
    record_audit(db, ctx.user.id, "settings.fetching", "on" if body.automatic else "off")
    db.commit()
    auto = request.app.state.auto_fetch
    auto.start() if body.automatic else auto.stop()
    return {"automatic": body.automatic}
