from api_helpers import make_account
from sqlalchemy import func, select

from njord.models import AuditEvent, BalanceSnapshot, BankTransaction, Position, ScheduledFlow


def csv_rows(account, rows):
    head = "Number,Date,Account,Amount,Subcategory,Memo\r\n"
    return head + "".join(
        f"{i},{d},{account},{amt},,{memo}\r\n" for i, (d, amt, memo) in enumerate(rows)
    )


def with_data(client, name, ref):
    acct = make_account(client, name, "current")
    r = client.post(
        f"/api/imports/transactions/commit?account_id={acct['id']}",
        files={
            "file": (
                "x.csv",
                csv_rows(
                    ref, [("05/11/2026", "-10.00", "SHOP"), ("06/11/2026", "20.00", "PAY")]
                ).encode(),
                "text/csv",
            )
        },
    )
    assert r.status_code == 200, r.text
    client.post(
        "/api/snapshots", json={"account_id": acct["id"], "as_of": "2026-11-30", "amount": "100.00"}
    )
    return acct


def test_the_usage_says_what_deleting_would_erase(client):
    acct = with_data(client, "Old account", "11-11-11 11111111")
    r = client.get(f"/api/accounts/{acct['id']}/usage")
    assert r.status_code == 200, r.text
    assert r.json() == {"snapshots": 1, "transactions": 2, "positions": 0, "flows": 0}


def test_deleting_an_account_erases_it_and_its_history_and_nothing_else(client, app):
    keep = with_data(client, "Keep", "22-22-22 22222222")
    gone = with_data(client, "Gone", "11-11-11 11111111")
    assert client.delete(f"/api/accounts/{gone['id']}").status_code == 204
    assert [a["id"] for a in client.get("/api/accounts").json()] == [keep["id"]]
    from njord.db import session_scope

    with session_scope(app.state.engine) as s:
        assert s.scalar(select(func.count()).select_from(BalanceSnapshot)) == 1
        assert s.scalar(select(func.count()).select_from(BankTransaction)) == 2
        assert (
            s.scalar(
                select(func.count())
                .select_from(BankTransaction)
                .where(BankTransaction.account_id == gone["id"])
            )
            == 0
        )


def test_shares_held_in_the_account_go_with_it(client, app):
    acct = make_account(client, "Shares", "investment", currency="USD")
    client.post(
        "/api/markets/positions",
        json={"account_id": acct["id"], "ticker": "ACME", "as_of": "2026-09-01", "shares": "10"},
    )
    assert client.get(f"/api/accounts/{acct['id']}/usage").json()["positions"] == 1
    assert client.delete(f"/api/accounts/{acct['id']}").status_code == 204
    from njord.db import session_scope

    with session_scope(app.state.engine) as s:
        assert s.scalar(select(func.count()).select_from(Position)) == 0


def test_a_flow_linked_to_the_account_is_kept_but_unlinked(client, app):
    acct = make_account(client, "Pays rent", "current")
    r = client.post(
        "/api/flows",
        json={
            "name": "Rent",
            "direction": "out",
            "amount": "500.00",
            "currency": "GBP",
            "frequency": "monthly",
            "day": 1,
            "start_date": "2026-01-01",
            "account_id": acct["id"],
        },
    )
    assert r.status_code in (200, 201), r.text
    assert client.get(f"/api/accounts/{acct['id']}/usage").json()["flows"] == 1
    assert client.delete(f"/api/accounts/{acct['id']}").status_code == 204
    from njord.db import session_scope

    with session_scope(app.state.engine) as s:
        flow = s.scalars(select(ScheduledFlow)).one()
        assert flow.account_id is None


def test_an_unknown_account_is_a_404_and_the_delete_is_audited_without_names(client, app):
    assert client.delete("/api/accounts/9999").status_code == 404
    acct = make_account(client, "Secret name", "current")
    assert client.delete(f"/api/accounts/{acct['id']}").status_code == 204
    from njord.db import session_scope

    with session_scope(app.state.engine) as s:
        events = [e for e in s.scalars(select(AuditEvent)) if e.action == "account.delete"]
        assert len(events) == 1 and "Secret" not in (events[0].target or "")


def test_deleting_needs_a_signed_in_user(anon):
    assert anon.delete("/api/accounts/1").status_code in (401, 403)
