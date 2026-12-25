from datetime import date

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from njord.api.deps import AuthContext, auth, csrf_protected, get_db
from njord.forecast import service
from njord.money import parse_percent_ppm, parse_typed_amount
from njord.security.audit import record_audit

router = APIRouter(tags=["forecast"])


class GrowthIn(BaseModel):
    growth: str = Field(max_length=12)


class GoalIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    target: str = Field(max_length=40)
    target_date: date
    account_id: int | None = None
    current: str = Field(default="0", max_length=40)


def _currency(request: Request) -> str:
    return request.app.state.settings.reporting_currency


@router.get("/forecast")
def forecast(
    request: Request,
    months: int = Query(default=120, ge=1, le=service.MAX_MONTHS),
    _: AuthContext = Depends(auth),
    db: Session = Depends(get_db),
):
    return service.build_forecast(db, date.today(), months, _currency(request))


@router.get("/forecast/assumptions")
def assumptions(request: Request, _: AuthContext = Depends(auth), db: Session = Depends(get_db)):
    return service.growth_rows(db, date.today(), _currency(request))


@router.put("/forecast/assumptions/{account_id}")
def set_assumption(
    account_id: int,
    body: GrowthIn,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    service.set_growth(db, account_id, parse_percent_ppm(body.growth))
    record_audit(db, ctx.user.id, "forecast.growth.set", f"account:{account_id}")
    db.commit()
    return {"account_id": account_id}


@router.get("/goals")
def goals(request: Request, _: AuthContext = Depends(auth), db: Session = Depends(get_db)):
    return service.goal_statuses(db, date.today(), _currency(request))


@router.post("/goals", status_code=201)
def create_goal(
    request: Request,
    body: GoalIn,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    currency = _currency(request)
    goal = service.create_goal(
        db,
        date.today(),
        body.name,
        parse_typed_amount(body.target, currency),
        body.target_date,
        body.account_id,
        parse_typed_amount(body.current, currency),
        currency,
    )
    record_audit(db, ctx.user.id, "goal.create", f"goal:{goal.id}")
    db.commit()
    return {"id": goal.id}


@router.delete("/goals/{goal_id}", status_code=204)
def delete_goal(
    goal_id: int, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    service.delete_goal(db, goal_id)
    record_audit(db, ctx.user.id, "goal.delete", f"goal:{goal_id}")
    db.commit()
