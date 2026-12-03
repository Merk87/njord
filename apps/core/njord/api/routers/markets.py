from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from njord.api.deps import AuthContext, auth, csrf_protected, get_db
from njord.fx.fetch import refresh as refresh_rates
from njord.markets import packages, service, tracker
from njord.security.audit import record_audit

router = APIRouter(prefix="/markets", tags=["markets"])


class PositionIn(BaseModel):
    account_id: int
    ticker: str = Field(min_length=1, max_length=20)
    as_of: date
    shares: str = Field(max_length=30)
    kind: str = Field(default="open_market", max_length=12)
    side: str = Field(default="buy", max_length=4)
    price: str | None = Field(default=None, max_length=30)
    grant_date: date | None = None
    grant_price: str | None = Field(default=None, max_length=30)


@router.get("")
def get_markets(
    request: Request,
    as_of: date | None = None,
    days: int = Query(default=90, ge=7, le=400),
    _: AuthContext = Depends(auth),
    db: Session = Depends(get_db),
):
    reporting = request.app.state.settings.reporting_currency
    return jsonable_encoder(tracker.build(db, as_of or date.today(), days, reporting))


@router.post("/positions", status_code=201)
def post_position(
    body: PositionIn, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    row = service.add_position(
        db,
        body.account_id,
        body.ticker,
        body.as_of,
        body.shares,
        body.kind,
        body.side,
        body.price,
        body.grant_date,
        body.grant_price,
    )
    record_audit(db, ctx.user.id, "markets.position", f"account:{body.account_id}")
    db.commit()
    return {"id": row.id}


@router.delete("/positions/{position_id}", status_code=204)
def remove_position(
    position_id: int, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    service.delete_position(db, position_id)
    record_audit(db, ctx.user.id, "markets.position.delete", f"position:{position_id}")
    db.commit()


@router.post("/refresh")
def refresh_now(
    request: Request, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    """Fetch the latest exchange rates and share prices now, instead of waiting for the timer."""
    state = request.app.state
    # Prices first (they say which currencies the shares are quoted in), then the rates those need,
    # then the values.
    prices = service.refresh(db, date.today(), state.market_get, value=False)
    rates = refresh_rates(db, date.today(), state.fx_get, state.settings.reporting_currency)
    prices.errors.extend(service.revalue_all(db, date.today()))
    record_audit(
        db, ctx.user.id, "markets.refresh", "", {"rates": rates.added, "prices": prices.prices}
    )
    db.commit()
    return {"rates": rates.added, "prices": prices.prices, "errors": rates.errors + prices.errors}


class PackageIn(BaseModel):
    total: str = Field(max_length=30)
    first_vest: date
    every_months: int = 12
    blocks: int | None = Field(default=None, ge=1, le=packages.MAX_BLOCKS)
    percents: list[Annotated[str, Field(max_length=12)]] | None = Field(
        default=None, max_length=packages.MAX_BLOCKS
    )
    grant_date: date | None = None
    grant_price: str | None = Field(default=None, max_length=30)


class NewPackageIn(PackageIn):
    account_id: int
    ticker: str = Field(min_length=1, max_length=20)


@router.post("/packages/preview")
def preview_package(
    body: PackageIn,
    as_of: date | None = None,
    _: AuthContext = Depends(csrf_protected),
):
    """What a package would add, block by block, and which blocks have already vested."""
    today = as_of or date.today()
    lots = packages.schedule(
        service.parse_shares(body.total),
        body.first_vest,
        body.every_months,
        blocks=body.blocks,
        percents=body.percents,
    )
    return {
        "lots": [
            {"on": day, "shares": packages.shares_text(shares), "vested": day <= today}
            for day, shares in lots
        ]
    }


@router.post("/packages", status_code=201)
def post_package(
    body: NewPackageIn, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    created = packages.create_package(
        db,
        body.account_id,
        body.ticker,
        body.total,
        body.first_vest,
        body.every_months,
        blocks=body.blocks,
        percents=body.percents,
        grant_date=body.grant_date,
        grant_price=body.grant_price,
    )
    record_audit(
        db, ctx.user.id, "markets.package", f"account:{body.account_id}", {"lots": len(created)}
    )
    db.commit()
    return {"created": len(created)}
