from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.api.deps import AuthContext, auth, get_db
from njord.api.schemas import MemberOut, MetaOut
from njord.models import AppMeta, HouseholdMember

router = APIRouter(tags=["meta"])
VERSION = "0.1.0"


@router.get("/meta/health")
def health():
    return {"status": "ok"}


@router.get("/meta", response_model=MetaOut)
def meta(request: Request, _: AuthContext = Depends(auth), db: Session = Depends(get_db)):
    origin = db.get(AppMeta, "data_origin")
    return MetaOut(
        is_demo=origin is not None and origin.value == "demo",
        reporting_currency=request.app.state.settings.reporting_currency,
        version=VERSION,
    )


@router.get("/members", response_model=list[MemberOut])
def members(_: AuthContext = Depends(auth), db: Session = Depends(get_db)):
    return [
        MemberOut(id=m.id, name=m.name)
        for m in db.scalars(select(HouseholdMember).order_by(HouseholdMember.id))
    ]
