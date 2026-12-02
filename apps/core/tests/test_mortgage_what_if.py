"""GET /mortgages/{id}?extra_monthly=: the projection with an extra amount overpaid every month,
and what has been overpaid this year."""

from datetime import date

from api_helpers import make_account


def mortgage(client, owed="100000.00", configure=True):
    acct = make_account(client, "Home loan", "mortgage")
    client.post(
        "/api/snapshots", json={"account_id": acct["id"], "as_of": "2026-01-01", "amount": owed}
    )
    if configure:
        r = client.put(f"/api/mortgages/{acct['id']}", json={"payment_day": 1, "basis": "daily"})
        assert r.status_code == 200, r.text
        r = client.post(
            f"/api/mortgages/{acct['id']}/terms",
            json={"effective_from": "2026-01-01", "rate": "3.65", "payment": "1000.00"},
        )
        assert r.status_code == 201, r.text
    return acct


def view(client, acct, extra=None):
    url = f"/api/mortgages/{acct['id']}"
    r = client.get(url if extra is None else f"{url}?extra_monthly={extra}")
    assert r.status_code == 200, r.text
    return r.json()


def test_an_extra_amount_each_month_pays_it_off_sooner_with_less_interest(client):
    acct = mortgage(client)
    base = view(client, acct)
    assert "what_if" not in base
    w = view(client, acct, "200.00")["what_if"]
    assert w["extra_monthly_minor"] == 20_000
    assert w["repaid_on"] < base["summary"]["repaid_on"] and w["never_repaid"] is False
    assert w["total_interest_minor"] < base["summary"]["total_interest_minor"]
    assert w["interest_saved_minor"] == (
        base["summary"]["total_interest_minor"] - w["total_interest_minor"]
    )
    assert w["months_left"] < base["summary"]["months_left"]
    first = w["schedule"][0]
    assert first["end"] == "2026-02-01" and first["overpayment_minor"] == 20_000
    # The same engine: the first month's interest is unchanged, the extra comes off after it.
    assert first["interest_minor"] == base["schedule"][0]["interest_minor"] == 31_000
    assert first["closing_minor"] == base["schedule"][0]["closing_minor"] - 20_000
    assert w["schedule"][-1]["closing_minor"] == 0


def test_the_normal_view_is_unchanged_by_a_what_if(client):
    acct = mortgage(client)
    base = view(client, acct)
    with_extra = view(client, acct, "50")
    with_extra.pop("what_if")
    assert with_extra == base


def test_the_extra_amount_must_be_above_zero_and_no_more_than_the_balance(client):
    acct = mortgage(client)
    for bad in ("0", "0.00", "-5.00", "100000.01", "abc", "1.234"):
        r = client.get(f"/api/mortgages/{acct['id']}?extra_monthly={bad}")
        assert r.status_code == 422, bad
    assert client.get(f"/api/mortgages/{acct['id']}?extra_monthly=" + "9" * 41).status_code == 422
    whole = view(client, acct, "100000.00")["what_if"]
    assert whole["schedule"][0]["closing_minor"] == 0  # all of it paid at the first payment


def test_a_mortgage_that_cannot_be_projected_has_no_what_if(client):
    acct = mortgage(client, configure=False)
    assert view(client, acct, "200.00")["what_if"] is None


def test_overpaid_this_year_adds_up_only_this_calendar_year(client):
    acct = mortgage(client)
    year = date.today().year
    for on, amount in ((f"{year}-01-10", "1000.00"), (f"{year - 1}-12-31", "500.00")):
        r = client.post(
            f"/api/mortgages/{acct['id']}/overpayments", json={"on": on, "amount": amount}
        )
        assert r.status_code == 201, r.text
    assert view(client, acct)["overpaid_this_year_minor"] == 100_000
    assert client.get("/api/mortgages").json()[0]["overpaid_this_year_minor"] == 100_000
