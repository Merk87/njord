from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.api.deps import AuthContext, auth, csrf_protected, get_db
from njord.api.schemas import FxIn, FxOut, SnapshotIn, SnapshotOut
from njord.ledger.snapshots import add_snapshot, delete_fx_rate, delete_snapshot, set_fx_rate
from njord.models import BalanceSnapshot, FxRate
from njord.money import format_rate, parse_rate, parse_typed_amount, typed_number
from njord.reporting.overview import build_overview
from njord.security.audit import record_audit

router = APIRouter(tags=["ledger"])
SOURCE_MANUAL = "manual"


def _snap(s: BalanceSnapshot) -> SnapshotOut:
    return SnapshotOut(
        id=s.id,
        account_id=s.account_id,
        as_of=s.as_of,
        amount_minor=s.amount_minor,
        currency=s.currency,
        source=s.source,
    )


@router.get("/snapshots", response_model=list[SnapshotOut])
def list_snapshots(
    account_id: int | None = None, _: AuthContext = Depends(auth), db: Session = Depends(get_db)
):
    query = select(BalanceSnapshot).order_by(
        BalanceSnapshot.as_of.desc(), BalanceSnapshot.id.desc()
    )
    if account_id is not None:
        query = query.where(BalanceSnapshot.account_id == account_id)
    return [_snap(s) for s in db.scalars(query)]


@router.post("/snapshots", response_model=SnapshotOut, status_code=201)
def create_snapshot(
    body: SnapshotIn, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    from njord.accounts.service import AccountError
    from njord.models import Account

    account = db.get(Account, body.account_id)
    if account is None:
        raise AccountError("unknown account")
    amount = parse_typed_amount(body.amount, account.currency)
    snap = add_snapshot(db, account.id, body.as_of, amount, SOURCE_MANUAL)
    record_audit(db, ctx.user.id, "snapshot.create", f"account:{account.id}")
    db.commit()
    return _snap(snap)


@router.delete("/snapshots/{snapshot_id}", status_code=204)
def remove_snapshot(
    snapshot_id: int, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    account_id = delete_snapshot(db, snapshot_id)
    record_audit(db, ctx.user.id, "snapshot.delete", f"account:{account_id}")
    db.commit()


@router.get("/fx-rates", response_model=list[FxOut])
def list_fx(_: AuthContext = Depends(auth), db: Session = Depends(get_db)):
    rows = db.scalars(select(FxRate).order_by(FxRate.as_of.desc(), FxRate.id.desc()))
    return [
        FxOut(
            id=r.id,
            as_of=r.as_of,
            base=r.base,
            quote=r.quote,
            rate=format_rate(r.rate_scaled),
            source=r.source,
        )
        for r in rows
    ]


@router.post("/fx-rates", response_model=FxOut, status_code=201)
def create_fx(
    body: FxIn, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    from njord.money import exponent

    base, quote = body.base.upper(), body.quote.upper()
    exponent(base), exponent(quote)  # validates both are known currencies
    if base == quote:
        raise HTTPException(status_code=422, detail="Base and quote currencies must differ")
    rate = set_fx_rate(
        db,
        body.as_of,
        base,
        quote,
        parse_rate(typed_number(body.rate, decimals=8, negative=False)),
        SOURCE_MANUAL,
    )
    record_audit(db, ctx.user.id, "fx.set", f"{base}/{quote}")
    db.commit()
    return FxOut(
        id=rate.id,
        as_of=rate.as_of,
        base=rate.base,
        quote=rate.quote,
        rate=format_rate(rate.rate_scaled),
        source=rate.source,
    )


@router.get("/reports/overview")
def overview(
    request: Request,
    view: str = "household",
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    _: AuthContext = Depends(auth),
    db: Session = Depends(get_db),
):
    from dataclasses import asdict

    end = end or date.today()
    start = start or end - timedelta(days=365)
    result = build_overview(
        db,
        view=view,
        start=start,
        end=end,
        reporting_currency=request.app.state.settings.reporting_currency,
    )
    return jsonable_encoder(asdict(result))


@router.delete("/fx-rates/{rate_id}", status_code=204)
def remove_fx(
    rate_id: int, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    delete_fx_rate(db, rate_id)
    record_audit(db, ctx.user.id, "fx.delete", f"fx:{rate_id}")
    db.commit()
