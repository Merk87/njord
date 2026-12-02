import hashlib
import json
import logging
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from njord.models import AuditEvent, HouseholdMember, SessionToken, User
from njord.security.audit import record_audit
from njord.security.headers import security_headers
from njord.security.passwords import hash_password, verify_password
from njord.security.ratelimit import LoginRateLimiter, RateLimited
from njord.security.sessions import create_session, resolve_session, revoke_session


@pytest.fixture
def user(session):
    member = HouseholdMember(name="Alex")
    session.add(member)
    session.flush()
    u = User(username="alex", password_hash="x", member_id=member.id)
    session.add(u)
    session.commit()
    return u


def test_passwords_use_argon2id_and_verify():
    hashed = hash_password("correct horse battery staple")
    assert hashed.startswith("$argon2id$")
    assert verify_password("correct horse battery staple", hashed) is True
    assert verify_password("wrong", hashed) is False
    assert verify_password("anything", "not-a-hash") is False
    assert hash_password("same") != hash_password("same")  # random salt


def test_session_stores_only_a_hash_of_the_token(session, user):
    token, csrf = create_session(session, user.id, ttl_hours=12)
    session.commit()
    row = session.scalars(select(SessionToken)).one()
    assert row.token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert token not in (row.token_hash, row.csrf_token) and row.csrf_token == csrf
    assert len(token) >= 40
    assert resolve_session(session, token).user_id == user.id
    assert resolve_session(session, "bogus") is None


def test_expired_session_resolves_to_none(session, user):
    start = datetime(2026, 1, 1, 12, 0)
    token, _ = create_session(session, user.id, ttl_hours=1, now=start)
    session.commit()
    assert resolve_session(session, token, now=start + timedelta(minutes=59)) is not None
    assert resolve_session(session, token, now=start + timedelta(hours=1, seconds=1)) is None


def test_revoked_session_no_longer_resolves(session, user):
    token, _ = create_session(session, user.id, ttl_hours=12)
    session.commit()
    revoke_session(session, token)
    session.commit()
    assert resolve_session(session, token) is None


def test_rate_limiter_blocks_the_sixth_attempt_then_recovers():
    clock = {"t": 0.0}
    limiter = LoginRateLimiter(max_attempts=5, window_seconds=300, clock=lambda: clock["t"])
    for _ in range(5):
        limiter.check("1.2.3.4|alex")
    with pytest.raises(RateLimited):
        limiter.check("1.2.3.4|alex")
    limiter.check("1.2.3.4|sam")  # other keys are independent
    clock["t"] = 301
    limiter.check("1.2.3.4|alex")


def test_rate_limiter_reset_clears_the_key():
    limiter = LoginRateLimiter(max_attempts=2, window_seconds=300, clock=lambda: 0.0)
    limiter.check("k")
    limiter.check("k")
    limiter.reset("k")
    limiter.check("k")


def test_security_headers():
    api = security_headers("/api/accounts")
    assert api["X-Content-Type-Options"] == "nosniff"
    assert api["X-Frame-Options"] == "DENY"
    assert api["Referrer-Policy"] == "no-referrer"
    assert api["Cache-Control"] == "no-store"
    assert "default-src 'self'" in api["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in api["Content-Security-Policy"]
    assert "Cache-Control" not in security_headers("/assets/app.js")


@pytest.mark.parametrize("key", ["password", "token", "amount", "csrf", "secret"])
def test_audit_rejects_sensitive_detail_keys(session, key):
    with pytest.raises(ValueError):
        record_audit(session, None, "x", "t", {key: "v"})
    with pytest.raises(ValueError):
        record_audit(session, None, "x", "t", {"nested": {key: "v"}})


def test_audit_records_event(session, user):
    record_audit(session, user.id, "account.create", "account:1", {"type": "current"})
    session.commit()
    event = session.scalars(select(AuditEvent)).one()
    assert (event.actor_user_id, event.action, event.target) == (
        user.id,
        "account.create",
        "account:1",
    )
    assert json.loads(event.detail_json) == {"type": "current"}


def test_security_helpers_do_not_log_secrets(session, user, caplog):
    caplog.set_level(logging.DEBUG)
    hashed = hash_password("hunter2-secret")
    verify_password("hunter2-secret", hashed)
    token, csrf = create_session(session, user.id, ttl_hours=1)
    resolve_session(session, token)
    text = caplog.text
    assert "hunter2-secret" not in text and token not in text and csrf not in text
