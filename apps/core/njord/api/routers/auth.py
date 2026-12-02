from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.api.deps import COOKIE, AuthContext, auth, csrf_protected, get_db
from njord.api.schemas import LoginIn, SessionOut, UserOut
from njord.models import HouseholdMember, User
from njord.security.audit import record_audit
from njord.security.passwords import hash_password, verify_password
from njord.security.ratelimit import RateLimited
from njord.security.sessions import create_session, revoke_session, tidy_sessions

router = APIRouter(prefix="/auth", tags=["auth"])
_DUMMY_HASH = hash_password("not-a-real-password")  # equalises timing for unknown users


def _user_out(user: User, member: HouseholdMember) -> UserOut:
    return UserOut(id=user.id, username=user.username, member_id=member.id, member_name=member.name)


@router.post("/login", response_model=SessionOut)
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    settings = request.app.state.settings
    key = f"{request.client.host if request.client else '?'}|{body.username.lower()}"
    try:
        request.app.state.limiter.check(key)
        # One address trying many usernames is also stopped.
        request.app.state.ip_limiter.check(request.client.host if request.client else "?")
    except RateLimited:
        raise HTTPException(status_code=429, detail="Too many attempts, try again later") from None
    user = db.scalar(select(User).where(User.username == body.username))
    ok = verify_password(body.password, user.password_hash if user else _DUMMY_HASH)
    if user is None or not ok:
        record_audit(db, None, "auth.login_failed", "", {"reason": "bad_credentials"})
        db.commit()
        raise HTTPException(status_code=401, detail="Incorrect username or password")
    request.app.state.limiter.reset(key)
    # A new session replaces the one the browser presented (no session fixation, no pile-up).
    presented = request.cookies.get(COOKIE)
    if presented:
        revoke_session(db, presented)
    token, csrf = create_session(db, user.id, settings.session_ttl_hours)
    tidy_sessions(db, user.id)
    record_audit(db, user.id, "auth.login", f"user:{user.id}")
    db.commit()
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        samesite="strict",
        secure=settings.cookie_secure,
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
