from datetime import date

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.api.deps import AuthContext, auth, csrf_protected, get_db
from njord.api.schemas import OwnerShareIn
from njord.flows import service
from njord.models import Account, FlowEntry, FlowOwner, HouseholdMember, ScheduledFlow
from njord.money import parse_typed_amount
from njord.security.audit import record_audit

router = APIRouter(prefix="/flows", tags=["flows"])


class FlowIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    direction: str = Field(max_length=8)
    amount: str = Field(max_length=40)
    # None takes the general currency.
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    frequency: str = Field(default="monthly", max_length=12)
    day: int = 1
    start_date: date
    end_date: date | None = None
    account_id: int | None = None
    owners: list[OwnerShareIn] | None = None


class EntryIn(BaseModel):
    amount: str = Field(max_length=40)


def _recent_periods(today: date) -> tuple[str, str]:
    index = today.year * 12 + today.month - 1 - 5
    year, month = divmod(index, 12)
    return f"{year:04d}-{month + 1:02d}", service.period_of(today)


def _out(db: Session, flow: ScheduledFlow, today: date) -> dict:
    first, last = _recent_periods(today)
    planned = {p: flow.amount_minor for p, _ in service.occurrences(flow, first, last)}
    actual = {
        e.period: e.amount_minor
        for e in db.scalars(select(FlowEntry).where(FlowEntry.flow_id == flow.id))
        if first <= e.period <= last
    }
    periods = sorted(set(planned) | set(actual))
    owners = db.execute(
        select(FlowOwner.member_id, HouseholdMember.name, FlowOwner.share_bp)
        .join(HouseholdMember, HouseholdMember.id == FlowOwner.member_id)
        .where(FlowOwner.flow_id == flow.id)
    ).all()
    account = db.get(Account, flow.account_id) if flow.account_id else None
    return {
        "id": flow.id,
        "name": flow.name,
        "direction": flow.direction,
        "amount_minor": flow.amount_minor,
        "currency": flow.currency,
        "frequency": flow.frequency,
        "day": flow.day,
        "start_date": flow.start_date,
        "end_date": flow.end_date,
        "account_id": flow.account_id,
        "account_name": account.name if account else None,
        "owners": [{"member_id": m, "member_name": n, "share_bp": b} for m, n, b in owners],
        "monthly_equivalent_minor": service.monthly_equivalent(flow),
        "recent": [
            {"period": p, "planned_minor": planned.get(p), "actual_minor": actual.get(p)}
            for p in periods
        ],
    }


@router.get("")
def list_flows(_: AuthContext = Depends(auth), db: Session = Depends(get_db)):
    today = date.today()
    return [_out(db, f, today) for f in service.all_flows(db)]


@router.post("", status_code=201)
def create_flow(
    request: Request,
    body: FlowIn,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    owners = {o.member_id: o.share_bp for o in body.owners} if body.owners else None
    if body.owners and len(owners) != len(body.owners):
        raise service.FlowError("a member appears twice in the shares")
    currency = (body.currency or request.app.state.settings.reporting_currency).upper()
    flow = service.create_flow(
        db,
        name=body.name,
        direction=body.direction,
        amount_minor=parse_typed_amount(body.amount, currency),
        currency=currency,
        frequency=body.frequency,
        day=body.day,
        start_date=body.start_date,
        end_date=body.end_date,
        account_id=body.account_id,
        owners=owners,
    )
    record_audit(db, ctx.user.id, "flow.create", f"flow:{flow.id}")
    db.commit()
    return {"id": flow.id}


@router.delete("/{flow_id}", status_code=204)
def delete_flow(
    flow_id: int, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    service.delete_flow(db, flow_id)
    record_audit(db, ctx.user.id, "flow.delete", f"flow:{flow_id}")
    db.commit()


@router.put("/{flow_id}/entries/{period}")
def put_entry(
    flow_id: int,
    period: str,
    body: EntryIn,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    flow = db.get(ScheduledFlow, flow_id)
    currency = flow.currency if flow else "GBP"
    service.set_entry(db, flow_id, period, parse_typed_amount(body.amount, currency))
    record_audit(db, ctx.user.id, "flow.entry.set", f"flow:{flow_id}")
    db.commit()
    return {"period": period}


@router.delete("/{flow_id}/entries/{period}", status_code=204)
def remove_entry(
    flow_id: int,
    period: str,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    service.delete_entry(db, flow_id, period)
    record_audit(db, ctx.user.id, "flow.entry.delete", f"flow:{flow_id}")
    db.commit()
