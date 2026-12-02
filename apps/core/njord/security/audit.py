import json

from sqlalchemy.orm import Session

from njord.models import AuditEvent

FORBIDDEN_KEYS = {"password", "token", "amount", "csrf", "secret"}


def _check(detail: object) -> None:
    if isinstance(detail, dict):
        for key, value in detail.items():
            if str(key).lower() in FORBIDDEN_KEYS:
                raise ValueError(f"audit detail must not contain {key!r}")
            _check(value)
    elif isinstance(detail, list | tuple):
        for item in detail:
            _check(item)


def record_audit(
    s: Session,
    actor_user_id: int | None,
    action: str,
    target: str = "",
    detail: dict | None = None,
) -> AuditEvent:
    detail = detail or {}
    _check(detail)
    event = AuditEvent(
        actor_user_id=actor_user_id,
        action=action,
        target=target,
        detail_json=json.dumps(detail, sort_keys=True),
    )
    s.add(event)
    s.flush()
    return event
