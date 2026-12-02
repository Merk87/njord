"""Closing a month: what is still missing for it, and the record that it was closed."""

from datetime import date

from api_helpers import audit_actions, make_account
from sqlalchemy import select
from tx_helpers import load

from njord.close.service import default_month
from njord.db import session_scope
from njord.models import AuditEvent, MonthClose


def status(client, month="2026-11"):
    r = client.get(f"/api/close/status?month={month}")
    assert r.status_code == 200, r.text
    return r.json()


def setup(client):
    """A current account from statement files, a pension typed by hand, a closed account."""
    current = make_account(client, "Current", "current")
    pension = make_account(client, "Pension", "pension")
    gone = make_account(client, "Old Saver", "savings")
    r = client.post(f"/api/accounts/{gone['id']}/close", json={"on": "2026-01-31"})
    assert r.status_code == 200, r.text
    load(
        client,
        current,
        "11-11-11 11111111",
        [
            ("05/10/2026", "-10.00", "Groceries", "Card Purchase Shop"),
            ("12/11/2026", "-20.00", "", "Card Purchase Mystery Shop"),
            ("13/11/2026", "-21.00", "", "Card Purchase Mystery Shop"),
            ("14/11/2026", "-5.00", "", "Card Purchase Other Place"),
            ("15/11/2026", "-7.00", "Groceries", "Card Purchase Shop"),
        ],
    )
    r = client.post(
        "/api/checkin",
        json={"as_of": "2026-11-30", "entries": [{"account_id": pension["id"], "amount": "100"}]},
    )
    assert r.status_code == 200, r.text
    return current, pension


def test_the_status_says_what_each_account_still_needs_for_the_month(client):
    current, pension = setup(client)
    s = status(client)
    assert (s["month"], s["month_end"], s["closed"], s["closed_at"]) == (
        "2026-11",
        "2026-11-30",
        False,
        None,
    )
    rows = {a["name"]: a for a in s["accounts"]}
    assert set(rows) == {"Current", "Pension"}  # closed accounts are left out
    assert rows["Current"] == {
        "account_id": current["id"],
        "name": "Current",
        "has_balance": False,
        "needs_statement": True,
        "has_statement": True,
    }
    assert rows["Pension"]["has_balance"] is True and rows["Pension"]["needs_statement"] is False
    assert (s["done"], s["total"], s["balances_missing"], s["statements_missing"]) == (1, 2, 1, 0)
    assert s["payees_need_category"] == 2  # Mystery Shop and Other Place


def test_a_month_without_the_statement_counts_it_missing(client):
    setup(client)
    s = status(client, "2026-09")
    current = next(a for a in s["accounts"] if a["name"] == "Current")
    assert current["needs_statement"] is True and current["has_statement"] is False
    assert s["statements_missing"] == 1 and s["payees_need_category"] == 0
    assert s["balances_missing"] == 2


def test_closing_records_the_month_once_and_answers_with_the_status(app, client):
    setup(client)
    r = client.post("/api/close", json={"month": "2026-11"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["closed"] is True and body["closed_at"] is not None
    assert body["balances_missing"] == 1  # closing never waits for what is missing
    again = client.post("/api/close", json={"month": "2026-11"}).json()
    assert again["closed"] is True and again["closed_at"] == body["closed_at"]
    assert status(client)["closed"] is True and status(client, "2026-10")["closed"] is False
    with session_scope(app.state.engine) as s:
        rows = list(s.scalars(select(MonthClose)))
        assert [(m.month, m.closed_by) for m in rows] == [("2026-11", 1)]
        events = list(s.scalars(select(AuditEvent).where(AuditEvent.action == "month.close")))
        assert [e.target for e in events] == ["month:2026-11", "month:2026-11"]
    assert "month.close" in audit_actions(app)


def test_bad_months_are_refused(client):
    for month in ("2026-13", "26-11", "november", "2026-1"):
        assert client.get(f"/api/close/status?month={month}").status_code == 422, month
        assert client.post("/api/close", json={"month": month}).status_code == 422, month
    assert client.post("/api/close", json={"month": "2999-01"}).status_code == 422  # not begun


def test_the_default_month_is_the_newest_that_has_ended():
    assert default_month(date(2026, 12, 1)) == date(2026, 11, 1)
    assert default_month(date(2026, 11, 30)) == date(2026, 10, 1)
    assert default_month(date(2026, 1, 15)) == date(2025, 12, 1)


def test_the_default_status_works_and_needs_a_session(client, anon):
    assert client.get("/api/close/status").status_code == 200
    assert anon.get("/api/close/status").status_code == 401
    assert anon.post("/api/close", json={"month": "2026-11"}).status_code == 401
