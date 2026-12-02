"""The general (reporting) currency is a setting: it can change, and Njord says which past rates
it needs in the new currency and fetches them only when asked."""

import json

from api_helpers import audit_actions, make_account


def balance(client, account_id, on, amount):
    r = client.post(
        "/api/snapshots", json={"account_id": account_id, "as_of": on, "amount": amount}
    )
    assert r.status_code == 201, r.text


def rates_answer(url):
    """The rate service: GBP into EUR at 1.15 on two days of each range asked for."""
    span = url.split("/v1/")[1].split("?")[0]
    start, end = span.split("..")
    return json.dumps({"rates": {start: {"EUR": "1.15"}, end: {"EUR": "1.16"}}})


def test_the_general_currency_is_shown_and_nothing_is_missing_when_all_is_in_it(client):
    acct = make_account(client, "Current", "current")
    balance(client, acct["id"], "2026-10-31", "100.00")
    assert client.get("/api/settings/currency").json() == {"currency": "GBP", "missing": []}


def test_changing_it_takes_effect_at_once_and_lists_the_rates_it_now_needs(app, client):
    acct = make_account(client, "Current", "current")
    balance(client, acct["id"], "2026-10-31", "100.00")
    r = client.put("/api/settings/currency", json={"currency": "EUR"})
    assert r.status_code == 200
    assert r.json() == {
        "currency": "EUR",
        "missing": [{"currency": "GBP", "needed_from": "2026-10-31", "rates_from": None}],
    }
    assert client.get("/api/meta").json()["reporting_currency"] == "EUR"
    assert "settings.currency" in audit_actions(app)


def test_rates_typed_from_the_first_date_needed_leave_nothing_missing(client):
    acct = make_account(client, "Current", "current")
    balance(client, acct["id"], "2026-10-31", "100.00")
    client.post(
        "/api/fx-rates", json={"as_of": "2026-10-30", "base": "GBP", "quote": "EUR", "rate": "1.15"}
    )
    assert client.put("/api/settings/currency", json={"currency": "EUR"}).json()["missing"] == []


def test_the_history_is_fetched_only_when_asked_and_then_nothing_is_missing(app, client):
    asked = []
    app.state.fx_get = lambda url: (asked.append(url), rates_answer(url))[1]
    acct = make_account(client, "Current", "current")
    balance(client, acct["id"], "2026-10-31", "100.00")
    client.put("/api/settings/currency", json={"currency": "EUR"})
    assert asked == []  # changing the currency fetches nothing by itself
    r = client.post("/api/fx-rates/fetch")
    assert r.status_code == 200 and r.json()["added"] > 0 and r.json()["errors"] == []
    assert all("base=GBP&symbols=EUR" in u for u in asked)
    assert client.get("/api/settings/currency").json()["missing"] == []
    assert "fx.fetch" in audit_actions(app)


def test_an_unknown_currency_is_refused(client):
    assert client.put("/api/settings/currency", json={"currency": "XYZ"}).status_code == 422
    assert client.get("/api/settings/currency").json()["currency"] == "GBP"
