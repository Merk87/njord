import hmac
import secrets
from collections.abc import Iterator
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from njord.models import HouseholdMember, SessionToken, User
from njord.security.sessions import resolve_session

COOKIE = "njord_session"


def get_db(request: Request) -> Iterator[Session]:
    session = Session(request.app.state.engine, expire_on_commit=False)
    try:
        yield session
    finally:
        session.close()


@dataclass
class AuthContext:
    user: User
    member: HouseholdMember
    session: SessionToken


def auth(request: Request, db: Session = Depends(get_db)) -> AuthContext:
    token = request.cookies.get(COOKIE)
    row = resolve_session(db, token) if token else None
    if row is None:
        db.commit()  # persist cleanup of an expired session
        raise HTTPException(status_code=401, detail="Not signed in")
    user = db.get(User, row.user_id)
    member = db.get(HouseholdMember, user.member_id)
    return AuthContext(user, member, row)


def csrf_protected(request: Request, ctx: AuthContext = Depends(auth)) -> AuthContext:
    sent = request.headers.get("x-csrf-token", "")
    if not secrets.compare_digest(sent.encode(), ctx.session.csrf_token.encode()):
        raise HTTPException(status_code=403, detail="Missing or invalid CSRF token")
    return ctx


LOOPBACK = {"127.0.0.1", "::1"}


def host_only(request: Request) -> None:
    """Only the desktop app's own window: its token in `X-Njord-Host`, from this computer.

    Anything else gets 404, as if the route did not exist: Docker and `serve.sh` have no token,
    and a device on the network never gets one."""
    expected = request.app.state.settings.host_token
    sent = request.headers.get("x-njord-host", "")
    client = request.client.host if request.client else ""
    if (
        not expected
        or client not in LOOPBACK
        or not hmac.compare_digest(sent.encode(), expected.encode())
    ):
        raise HTTPException(status_code=404, detail="Not Found")
