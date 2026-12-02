"""Free-text and numeric-as-text request fields have a length cap, so oversized input is refused
with a 422 before any parsing. Ordinary values are unaffected."""

from api_helpers import make_account


def too_long(r):
    return r.status_code == 422 and "at most" in r.text


def test_savings_rate_text_is_capped(client):
    acct = make_account(client, "ISA", "cash_isa")
    url = f"/api/savings/{acct['id']}/terms"
    long = {"effective_from": "2026-01-01", "rate": "4." + "0" * 40}
    assert too_long(client.post(url, json=long))
    assert (
        client.post(url, json={"effective_from": "2026-01-01", "rate": "4.25"}).status_code == 201
    )


def test_mortgage_basis_is_capped(client):
    acct = make_account(client, "Mortgage", "mortgage")
    r = client.put(f"/api/mortgages/{acct['id']}", json={"payment_day": 1, "basis": "x" * 500})
    assert too_long(r)


def test_account_type_is_capped(client):
    inst = client.post("/api/institutions", json={"name": "Bank"}).json()
    members = client.get("/api/members").json()
    body = {
        "institution_id": inst["id"],
        "name": "Acct",
        "type": "t" * 500,
        "currency": "GBP",
        "owners": [{"member_id": members[0]["id"], "share_bp": 10000}],
    }
    assert too_long(client.post("/api/accounts", json=body))


def test_flow_direction_and_frequency_are_capped(client):
    base = {"name": "Rent", "direction": "in", "amount": "10", "start_date": "2026-01-01"}
    assert too_long(client.post("/api/flows", json={**base, "direction": "i" * 100}))
    assert too_long(client.post("/api/flows", json={**base, "frequency": "m" * 100}))


def test_package_percent_entries_are_capped(client):
    body = {"total": "100", "first_vest": "2026-01-01", "percents": ["5" * 200, "5"]}
    assert too_long(client.post("/api/markets/packages/preview", json=body))
