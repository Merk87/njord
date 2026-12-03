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


class CodeIn(BaseModel):
    code: str = Field(max_length=40)


class SetupIn(CodeIn):
    people: list[str] = Field(default_factory=list, max_length=50)
    me: int = 0
    username: str = Field(max_length=100)
    password: str = Field(max_length=500)
    currency: str | None = Field(default=None, max_length=3)  # default: NJORD_REPORTING_CURRENCY


def _require_code(request: Request, db: Session, code: str) -> None:
    """Setup is still open, this address has tries left, and the code is right."""
    state = request.app.state
    if not setup_needed(db):
        raise HTTPException(status_code=409, detail="Njord is already set up: sign in instead")
    address = request.client.host if request.client else "?"
    try:
        state.setup_limiter.check(address)
    except RateLimited:
        raise HTTPException(status_code=429, detail="Too many attempts, try again later") from None
    if not code_matches(state.setup_code, code):
        record_audit(db, None, "setup.code_refused", "")
        db.commit()
        raise HTTPException(status_code=403, detail="That setup code is not right")
    state.setup_limiter.reset(address)  # the right code clears the count, as sign-in does


@router.get("/setup")
def setup_status(db: Session = Depends(get_db)):
    return {"needed": setup_needed(db)}


@router.post("/setup/check", status_code=204)
def check_code(body: CodeIn, request: Request, db: Session = Depends(get_db)):
    """Step 1 of the setup screens: is this the code? Nothing is created."""
    _require_code(request, db, body.code)


@router.post("/setup", response_model=SessionOut)
def run_setup(body: SetupIn, request: Request, response: Response, db: Session = Depends(get_db)):
    state = request.app.state
    _require_code(request, db, body.code)
    currency = body.currency or state.settings.reporting_currency
    try:
        user = complete_setup(
            db,
            people=body.people,
            me=body.me,
            username=body.username,
            password=body.password,
            currency=currency,
        )
    except SetupDone:
        raise HTTPException(
            status_code=409, detail="Njord is already set up: sign in instead"
        ) from None
    record_audit(db, user.id, "setup.complete", f"user:{user.id}", {"currency": currency})
    state.setup_code = None
    state.settings.reporting_currency = currency
    return start_session(db, user, request, response)
