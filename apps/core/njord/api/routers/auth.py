from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from njord.accounts.people import check_sign_in
from njord.api.deps import COOKIE, AuthContext, auth, csrf_protected, get_db
from njord.api.schemas import LoginIn, SessionOut, UserOut
from njord.models import HouseholdMember, User
from njord.security.audit import record_audit
from njord.security.passwords import hash_password, verify_password
from njord.security.ratelimit import RateLimited
from njord.security.sessions import (
    create_session,
    revoke_other_sessions,
    revoke_session,
    tidy_sessions,
)

router = APIRouter(prefix="/auth", tags=["auth"])
_DUMMY_HASH = hash_password("not-a-real-password")  # equalises timing for unknown users


def _user_out(user: User, member: HouseholdMember) -> UserOut:
    return UserOut(id=user.id, username=user.username, member_id=member.id, member_name=member.name)


@router.post("/login", response_model=SessionOut)
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    key = f"{request.client.host if request.client else '?'}|{body.username.lower()}"
    try:
        request.app.state.limiter.check(key)
        # One address trying many usernames is also stopped.
        request.app.state.ip_limiter.check(request.client.host if request.client else "?")
    except RateLimited:
        raise HTTPException(status_code=429, detail="Too many attempts, try again later") from None
    user = db.scalar(select(User).where(func.lower(User.username) == body.username.lower()))
    ok = verify_password(body.password, user.password_hash if user else _DUMMY_HASH)
    if user is None or not ok:
        record_audit(db, None, "auth.login_failed", "", {"reason": "bad_credentials"})
        db.commit()
        raise HTTPException(status_code=401, detail="Incorrect username or password")
    request.app.state.limiter.reset(key)
    record_audit(db, user.id, "auth.login", f"user:{user.id}")
    return start_session(db, user, request, response)


def start_session(db: Session, user: User, request: Request, response: Response) -> SessionOut:
    """Sign `user` in: a new session cookie and CSRF token (used by sign-in and by setup)."""
    settings = request.app.state.settings
    # A new session replaces the one the browser presented (no session fixation, no pile-up).
    presented = request.cookies.get(COOKIE)
    if presented:
        revoke_session(db, presented)
    token, csrf = create_session(db, user.id, settings.session_ttl_hours)
    tidy_sessions(db, user.id)
    db.commit()
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        samesite="strict",
        # Secure whenever the session starts over HTTPS (sharing at home), not only by setting.
        secure=settings.cookie_secure or request.url.scheme == "https",
        max_age=settings.session_ttl_hours * 3600,
        path="/api",
    )
    return SessionOut(
        user=_user_out(user, db.get(HouseholdMember, user.member_id)), csrf_token=csrf
    )


@router.get("/me", response_model=SessionOut)
def me(ctx: AuthContext = Depends(auth)):
    return SessionOut(user=_user_out(ctx.user, ctx.member), csrf_token=ctx.session.csrf_token)


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    revoke_session(db, request.cookies[COOKIE])
    record_audit(db, ctx.user.id, "auth.logout", f"user:{ctx.user.id}")
    db.commit()
    response.delete_cookie(COOKIE, path="/api")


class PasswordIn(BaseModel):
    current: str = Field(max_length=500)
    new: str = Field(max_length=500)


@router.put("/password", status_code=204)
def change_password(
    body: PasswordIn, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    """Your own password, with the current one. Every other session of yours ends."""
    if not verify_password(body.current, ctx.user.password_hash):
        record_audit(db, ctx.user.id, "auth.password_change_refused", f"user:{ctx.user.id}")
        db.commit()
        raise HTTPException(status_code=403, detail="The current password is not right")
    if body.new == body.current:
        raise HTTPException(
            status_code=422, detail="Choose a password different from the current one"
        )
    check_sign_in(ctx.user.username, body.new)
    ctx.user.password_hash = hash_password(body.new)
    revoke_other_sessions(db, ctx.user.id, ctx.session.id)
    record_audit(db, ctx.user.id, "auth.password_change", f"user:{ctx.user.id}")
    db.commit()
