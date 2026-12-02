"""First run from the browser: `GET /api/setup` and `POST /api/setup` (no sign-in yet, by design).

Guarded by the one-time code the server prints while nobody can sign in, a rate limit on attempts,
the Origin check every write passes, and closed for good once the first sign-in exists.
"""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from njord.api.deps import get_db
from njord.api.routers.auth import start_session
from njord.api.schemas import SessionOut
from njord.security.audit import record_audit
from njord.security.ratelimit import RateLimited
from njord.setup import SetupDone, code_matches, complete_setup, setup_needed

router = APIRouter(tags=["setup"])


class SetupIn(BaseModel):
    code: str = Field(max_length=40)
    people: list[str] = Field(default_factory=list, max_length=50)
    me: int = 0
    username: str = Field(max_length=100)
    password: str = Field(max_length=500)
    demo: bool = False


@router.get("/setup")
def setup_status(db: Session = Depends(get_db)):
    return {"needed": setup_needed(db)}


@router.post("/setup", response_model=SessionOut)
def run_setup(body: SetupIn, request: Request, response: Response, db: Session = Depends(get_db)):
    state = request.app.state
    if not setup_needed(db):
        raise HTTPException(status_code=409, detail="Njord is already set up: sign in instead")
    try:
        state.setup_limiter.check(request.client.host if request.client else "?")
    except RateLimited:
        raise HTTPException(status_code=429, detail="Too many attempts, try again later") from None
    if not code_matches(state.setup_code, body.code):
        record_audit(db, None, "setup.code_refused", "")
        db.commit()
        raise HTTPException(status_code=403, detail="That setup code is not right")
    try:
        user = complete_setup(
            db,
            people=body.people,
            me=body.me,
            username=body.username,
            password=body.password,
            demo=body.demo,
        )
    except SetupDone:
        raise HTTPException(
            status_code=409, detail="Njord is already set up: sign in instead"
        ) from None
    record_audit(db, user.id, "setup.complete", f"user:{user.id}", {"demo": body.demo})
    state.setup_code = None
    return start_session(db, user, request, response)
