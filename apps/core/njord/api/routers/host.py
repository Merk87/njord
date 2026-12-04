"""Routes for the desktop app's own window only (`host_only`): the setup code, so the first run
needs no terminal, and a new password for someone who lost theirs while nobody else can sign in.

They need no session by design: the token the app hands to its window, and the request coming from
this computer, are the proof. Elsewhere (Docker, scripts/serve.sh) they answer 404.
"""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.accounts.people import reset_password_on_this_computer
from njord.api.deps import get_db, host_only
from njord.models import HouseholdMember, User
from njord.security.audit import record_audit
from njord.security.ratelimit import RateLimited

router = APIRouter(prefix="/host", tags=["host"], dependencies=[Depends(host_only)])


class PasswordIn(BaseModel):
    password: str = Field(max_length=500)


@router.get("/setup-code")
def setup_code(request: Request):
    return {"code": request.app.state.setup_code}


@router.get("/sign-ins")
def sign_ins(db: Session = Depends(get_db)):
    rows = db.execute(
        select(User.id, User.username, HouseholdMember.name)
        .join(HouseholdMember, HouseholdMember.id == User.member_id)
        .order_by(HouseholdMember.id, User.id)
    )
    return [{"user_id": uid, "username": username, "name": name} for uid, username, name in rows]


@router.put("/sign-ins/{user_id}/password", status_code=204)
def new_password(user_id: int, body: PasswordIn, request: Request, db: Session = Depends(get_db)):
    try:
        request.app.state.host_limiter.check("host")
    except RateLimited:
        raise HTTPException(status_code=429, detail="Too many attempts, try again later") from None
    reset_password_on_this_computer(db, user_id, body.password)
    record_audit(db, None, "host.password.reset", f"user:{user_id}")
    db.commit()
    return Response(status_code=204)
