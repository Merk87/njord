from sqlalchemy import select

from njord.db import session_scope
from njord.models import AuditEvent

PASSWORD = "correct horse battery staple"


def audit_actions(app):
    with session_scope(app.state.engine) as s:
        return [e.action for e in s.scalars(select(AuditEvent).order_by(AuditEvent.id))]


def make_account(client, name="Current", type_="current", currency="GBP", owners=None):
    inst = client.post("/api/institutions", json={"name": f"Bank {name}"}).json()
    members = client.get("/api/members").json()
    body = {
        "institution_id": inst["id"],
        "name": name,
        "type": type_,
        "currency": currency,
        "owners": owners or [{"member_id": members[0]["id"], "share_bp": 10000}],
    }
    r = client.post("/api/accounts", json=body)
    assert r.status_code == 201, r.text
    return r.json()
