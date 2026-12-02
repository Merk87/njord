"""An account's currency can change only while nothing is stored in it."""

from api_helpers import audit_actions, make_account


def test_an_empty_account_changes_currency(app, client):
    acct = make_account(client, "Travel", "current")
    r = client.put(f"/api/accounts/{acct['id']}/currency", json={"currency": "EUR"})
    assert r.status_code == 200 and r.json()["currency"] == "EUR"
    assert "account.currency" in audit_actions(app)


def test_an_account_with_a_balance_keeps_its_currency_and_says_why(client):
    acct = make_account(client, "Current", "current")
    client.post(
        "/api/snapshots", json={"account_id": acct["id"], "as_of": "2026-11-30", "amount": "10.00"}
    )
    r = client.put(f"/api/accounts/{acct['id']}/currency", json={"currency": "EUR"})
    assert r.status_code == 409
    assert "balances" in r.json()["detail"]
    assert client.get("/api/accounts").json()[0]["currency"] == "GBP"


def test_an_unknown_currency_is_refused(client):
    acct = make_account(client, "Travel", "current")
    assert (
        client.put(f"/api/accounts/{acct['id']}/currency", json={"currency": "XYZ"}).status_code
        == 422
    )
