import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from njord.models import SessionToken


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(
    s: Session, user_id: int, ttl_hours: int, now: datetime | None = None
) -> tuple[str, str]:
    """Create a session. Returns (token, csrf_token). Only a hash of the token is stored."""
    now = now or _now()
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    s.add(
        SessionToken(
            user_id=user_id,
            token_hash=_hash(token),
            csrf_token=csrf,
            expires_at=now + timedelta(hours=ttl_hours),
            created_at=now,
        )
    )
    s.flush()
    return token, csrf


def resolve_session(s: Session, token: str, now: datetime | None = None) -> SessionToken | None:
    now = now or _now()
    row = s.scalar(select(SessionToken).where(SessionToken.token_hash == _hash(token)))
    if row is None:
        return None
    if row.expires_at <= now:
        s.delete(row)
        s.flush()
        return None
    return row


MAX_SESSIONS_PER_USER = 10


def tidy_sessions(s: Session, user_id: int, now: datetime | None = None) -> None:
    """Drop every expired session, and keep only this user's newest few."""
    now = now or _now()
    s.execute(delete(SessionToken).where(SessionToken.expires_at <= now))
    rows = s.scalars(
        select(SessionToken)
        .where(SessionToken.user_id == user_id)
        .order_by(SessionToken.created_at.desc(), SessionToken.id.desc())
    ).all()
    for old in rows[MAX_SESSIONS_PER_USER:]:
        s.delete(old)
    s.flush()


def revoke_session(s: Session, token: str) -> None:
    s.execute(delete(SessionToken).where(SessionToken.token_hash == _hash(token)))
    s.flush()
