from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session

from njord.api.deps import AuthContext, auth, get_db
from njord.reporting.flow import flow_detail, flow_focus, flow_report, resolve_period

router = APIRouter(tags=["reports"])

# household | joint | member:<id>, as on /reports/overview; an unknown view is a 404.
VIEW = Query(default="household", min_length=1, max_length=40)


@router.get("/reports/flow")
def flow(
    request: Request,
    period: Literal["latest", "previous", "year"] = Query(default="latest"),
    end: date | None = None,
    view: str = VIEW,
    _: AuthContext = Depends(auth),
    db: Session = Depends(get_db),
):
    """Where the money of a month (or the last twelve) came from and went: nodes and links."""
    currency = request.app.state.settings.reporting_currency
    last, months = resolve_period(db, end or date.today(), period, currency)
    return jsonable_encoder(flow_report(db, last, months, currency, view))


@router.get("/reports/flow/detail")
def flow_node(
    request: Request,
    node: str = Query(min_length=1, max_length=200),
    period: Literal["latest", "previous", "year"] = Query(default="latest"),
    end: date | None = None,
    view: str = VIEW,
    payee: str | None = Query(default=None, min_length=1, max_length=200),
    _: AuthContext = Depends(auth),
    db: Session = Depends(get_db),
):
    """The payments and payees behind one node of the flow chart, optionally of one payee."""
    currency = request.app.state.settings.reporting_currency
    last, months = resolve_period(db, end or date.today(), period, currency)
    return jsonable_encoder(flow_detail(db, last, months, node, currency, view, payee))


@router.get("/reports/flow/focus")
def flow_focused(
    request: Request,
    node: str = Query(min_length=1, max_length=200),
    period: Literal["latest", "previous", "year"] = Query(default="latest"),
    end: date | None = None,
    view: str = VIEW,
    _: AuthContext = Depends(auth),
    db: Session = Depends(get_db),
):
    """The part of the flow that one node belongs to, redrawn on its own."""
    currency = request.app.state.settings.reporting_currency
    last, months = resolve_period(db, end or date.today(), period, currency)
    return jsonable_encoder(flow_focus(db, last, months, node, currency, view))
