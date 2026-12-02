from datetime import date

from api_helpers import make_account


def shift(d: date, months: int, day: int = 28) -> date:
    index = d.year * 12 + d.month - 1 + months
    return date(index // 12, index % 12 + 1, day)


TODAY = date.today()


def savings(client, balance="1000.00", name="Tidewell"):
    acct = make_account(client, name, "savings")
    client.post(
        "/api/snapshots",
        json={"account_id": acct["id"], "as_of": TODAY.isoformat(), "amount": balance},
    )
    return acct


def monthly_flow(client, acct, amount="300.00", direction="in"):
    r = client.post(
        "/api/flows",
        json={
            "name": "Top-up",
            "direction": direction,
            "amount": amount,
            "currency": "GBP",
            "frequency": "monthly",
            "day": 1,
            "start_date": shift(TODAY, -1, 1).isoformat(),
            "account_id": acct["id"],
        },
    )
    assert r.status_code == 201, r.text


def test_scheduled_contributions_build_the_projected_net_worth(client):
    acct = savings(client)
    monthly_flow(client, acct)
    data = client.get("/api/forecast?months=3").json()
    nets = [p["net_worth"] for p in data["series"]]
    assert nets == [100_000, 130_000, 160_000, 190_000]
    assert data["series"][0]["date"] == TODAY.isoformat()
    assert data["is_projection"] is True


def test_growth_assumptions_apply_and_are_listed(client):
    acct = savings(client)
    assert (
        client.put(f"/api/forecast/assumptions/{acct['id']}", json={"growth": "12"}).status_code
        == 200
    )
    data = client.get("/api/forecast?months=1").json()
    assert data["series"][1]["net_worth"] == 101_000
    rows = client.get("/api/forecast/assumptions").json()
    assert rows[0]["growth"] == "12.00"
    assert (
        client.put(f"/api/forecast/assumptions/{acct['id']}", json={"growth": "abc"}).status_code
        == 422
    )


def test_income_in_no_account_accumulates_as_unallocated_cash(client):
    members = client.get("/api/members").json()
    client.post(
        "/api/flows",
        json={
            "name": "Side income",
            "direction": "in",
            "amount": "650.00",
            "currency": "GBP",
            "frequency": "monthly",
            "day": 1,
            "start_date": shift(TODAY, -1, 1).isoformat(),
            "owners": [{"member_id": members[0]["id"], "share_bp": 10000}],
        },
    )
    data = client.get("/api/forecast?months=2").json()
    assert [p["net_worth"] for p in data["series"]] == [0, 65_000, 130_000]
    assert data["unallocated_minor"] == 130_000


def test_a_mortgage_follows_its_schedule(client):
    acct = make_account(client, "Home", "mortgage")
    client.post(
        "/api/snapshots",
        json={"account_id": acct["id"], "as_of": TODAY.isoformat(), "amount": "100000.00"},
    )
    client.put(f"/api/mortgages/{acct['id']}", json={"payment_day": 1, "basis": "daily"})
    client.post(
        f"/api/mortgages/{acct['id']}/terms",
        json={
            "effective_from": shift(TODAY, -12, 1).isoformat(),
            "rate": "0",
            "payment": "1000.00",
        },
    )
    data = client.get("/api/forecast?months=2").json()
    assert [p["liabilities"] for p in data["series"]] == [10_000_000, 9_900_000, 9_800_000]


def test_months_are_bounded(client):
    assert client.get("/api/forecast?months=0").status_code == 422
    assert client.get("/api/forecast?months=1000").status_code == 422


def test_a_savings_goal_reports_the_extra_needed_each_month(client):
    acct = savings(client)
    monthly_flow(client, acct)
    r = client.post(
        "/api/goals",
        json={
            "name": "Deposit",
            "target": "2,200.00",
            "target_date": shift(TODAY, 3).isoformat(),
            "account_id": acct["id"],
        },
    )
    assert r.status_code == 201, r.text
    goal = client.get("/api/goals").json()[0]
    assert goal["months"] == 3
    assert goal["current_minor"] == 100_000
    assert goal["projected_minor"] == 190_000
    assert goal["shortfall_minor"] == 30_000
    assert goal["extra_monthly_minor"] == 10_000
    assert goal["required_monthly_minor"] == 40_000
    assert goal["on_track"] is False


def test_a_goal_without_an_account_uses_the_typed_current_amount(client):
    r = client.post(
        "/api/goals",
        json={
            "name": "Holiday",
            "target": "1,200.00",
            "target_date": shift(TODAY, 12).isoformat(),
            "current": "0",
        },
    )
    assert r.status_code == 201
    goal = client.get("/api/goals").json()[0]
    assert goal["required_monthly_minor"] == 10_000 and goal["on_track"] is False
    assert client.delete(f"/api/goals/{goal['id']}").status_code == 204
    assert client.get("/api/goals").json() == []


def test_goal_validation(client):
    bad = {"name": "x", "target": "0", "target_date": shift(TODAY, 3).isoformat()}
    assert client.post("/api/goals", json=bad).status_code == 422
    past = {"name": "x", "target": "100", "target_date": "2020-01-01"}
    assert client.post("/api/goals", json=past).status_code == 422


def test_an_accountless_flow_in_another_currency_is_left_out_with_a_warning(client):
    members = client.get("/api/members").json()
    client.post(
        "/api/flows",
        json={
            "name": "Yen income",
            "direction": "in",
            "amount": "1000",
            "currency": "JPY",
            "frequency": "monthly",
            "day": 1,
            "start_date": shift(TODAY, -1, 1).isoformat(),
            "owners": [{"member_id": members[0]["id"], "share_bp": 10000}],
        },
    )
    data = client.get("/api/forecast?months=2").json()
    assert [p["net_worth"] for p in data["series"]] == [0, 0, 0]
    assert any("Yen income" in w for w in data["warnings"])


def _flow_day_25(client, acct):
    client.post(
        "/api/flows",
        json={
            "name": "Top-up",
            "direction": "in",
            "amount": "300.00",
            "currency": "GBP",
            "frequency": "monthly",
            "day": 25,
            "start_date": "2026-01-01",
            "account_id": acct["id"],
        },
    )


def test_a_flow_due_later_this_month_is_counted_in_the_first_projected_month(client, app):
    from njord.db import session_scope
    from njord.forecast.service import build_forecast

    acct = make_account(client, "Pot", "savings")
    client.post(
        "/api/snapshots",
        json={"account_id": acct["id"], "as_of": "2026-11-01", "amount": "1000.00"},
    )
    _flow_day_25(client, acct)
    with session_scope(app.state.engine) as s:
        before = build_forecast(s, date(2026, 11, 5), 2)  # the 25th is still ahead
        after = build_forecast(s, date(2026, 11, 26), 2)  # the 25th has passed
    assert [p["net_worth"] for p in before["series"]] == [100_000, 160_000, 190_000]
    assert [p["net_worth"] for p in after["series"]] == [100_000, 130_000, 160_000]


def test_a_goal_this_month_still_needs_at_least_one_month_and_far_goals_are_refused(client):
    acct = savings(client)
    near = date.today().replace(day=28) if date.today().day < 28 else shift(TODAY, 1)
    r = client.post(
        "/api/goals",
        json={
            "name": "Soon",
            "target": "2000.00",
            "target_date": near.isoformat(),
            "account_id": acct["id"],
        },
    )
    assert r.status_code == 201
    goal = client.get("/api/goals").json()[0]
    assert goal["months"] >= 1
    far = shift(TODAY, 500)
    bad = client.post(
        "/api/goals", json={"name": "Far", "target": "1.00", "target_date": far.isoformat()}
    )
    assert bad.status_code == 422


# ---- fixed-rate savings feed the forecast ---------------------------------------------------


def aer_term(client, acct, frm, rate, until=None):
    r = client.post(
        f"/api/savings/{acct['id']}/terms",
        json={"effective_from": frm, "rate": rate, "fixed_until": until},
    )
    assert r.status_code == 201, r.text


def test_a_fixed_rate_drives_the_projection_of_that_account(client):
    from njord.forecast.service import future_months
    from njord.savings.engine import RateTerm, forecast_rates, simulate_rates

    acct = savings(client, "10,000.00", "Fixed saver")
    aer_term(client, acct, shift(TODAY, -1, 1).isoformat(), "4.00")
    data = client.get("/api/forecast?months=12").json()
    terms = [RateTerm(shift(TODAY, -1, 1), 40_000, None)]
    expected = simulate_rates(
        1_000_000, forecast_rates(terms, future_months(TODAY, 12), 0), [0] * 12
    )
    assert [p["net_worth"] for p in data["series"][1:]] == expected
    assert 1_039_000 <= expected[-1] <= 1_041_000  # a year at 4.00% AER
    assert data["series"][-1]["net_worth"] > data["series"][0]["net_worth"]


def test_the_rate_that_follows_takes_over_when_the_fixed_period_ends(client):
    acct = savings(client, "10,000.00", "Fixed saver")
    aer_term(client, acct, shift(TODAY, -1, 1).isoformat(), "5.00", shift(TODAY, 5, 28).isoformat())
    aer_term(client, acct, shift(TODAY, 6, 1).isoformat(), "0.00")
    flat_after = client.get("/api/forecast?months=12").json()["series"]
    assert flat_after[-1]["net_worth"] == flat_after[8]["net_worth"]  # 0% after the fixed period
    assert flat_after[6]["net_worth"] > flat_after[2]["net_worth"]  # 5% before it
    assert not any(
        "fixed rate" in w for w in client.get("/api/forecast?months=12").json()["warnings"]
    )


def test_an_ended_fixed_rate_with_nothing_after_it_is_flagged(client):
    acct = savings(client, "10,000.00", "Fixed saver")
    aer_term(client, acct, shift(TODAY, -2, 1).isoformat(), "5.00", shift(TODAY, 3, 28).isoformat())
    warnings = client.get("/api/forecast?months=12").json()["warnings"]
    assert any("Fixed saver" in w and "fixed rate ends" in w for w in warnings)


def test_monthly_contributions_earn_the_fixed_rate_too(client):
    acct = savings(client, "0.00", "Tidewell")
    monthly_flow(client, acct, "300.00")
    flat = client.get("/api/forecast?months=12").json()["series"][-1]["net_worth"]
    aer_term(client, acct, shift(TODAY, -1, 1).isoformat(), "5.00")
    grown = client.get("/api/forecast?months=12").json()["series"][-1]["net_worth"]
    assert flat == 360_000 and 360_000 < grown < 380_000


def test_the_assumptions_list_says_when_a_rate_comes_from_terms(client):
    acct = savings(client, "100.00", "Fixed saver")
    aer_term(client, acct, shift(TODAY, -1, 1).isoformat(), "4.10")
    rows = client.get("/api/forecast/assumptions").json()
    row = next(r for r in rows if r["account_id"] == acct["id"])
    assert row["from_terms"] is True and row["growth"] == "4.10"
    forecast = client.get("/api/forecast?months=3").json()["assumptions"]
    assert next(a for a in forecast if a["account_id"] == acct["id"])["from_terms"] is True


def euro_flow(client, acct, amount="100.00", currency=None):
    body = {
        "name": "Euro top-up",
        "direction": "in",
        "amount": amount,
        "frequency": "monthly",
        "day": 1,
        "start_date": shift(TODAY, -1, 1).isoformat(),
        "account_id": acct["id"],
    }
    if currency:
        body["currency"] = currency
    r = client.post("/api/flows", json=body)
    assert r.status_code == 201, r.text


def test_a_flow_in_another_currency_counts_at_todays_rate(client):
    acct = make_account(client, "Euro savings", "savings", currency="EUR")
    client.post(
        "/api/snapshots",
        json={"account_id": acct["id"], "as_of": TODAY.isoformat(), "amount": "1000.00"},
    )
    client.post(
        "/api/fx-rates",
        json={"as_of": TODAY.isoformat(), "base": "EUR", "quote": "GBP", "rate": "0.85"},
    )
    euro_flow(client, acct, currency="EUR")
    data = client.get("/api/forecast?months=2").json()
    assert [p["net_worth"] for p in data["series"]] == [85_000, 93_500, 102_000]
    assert not any("Euro top-up" in w for w in data["warnings"])


def test_a_flow_with_no_rate_is_left_out_and_says_which_rate_is_missing(client):
    acct = make_account(client, "Euro savings", "savings", currency="EUR")
    euro_flow(client, acct, currency="EUR")
    warnings = client.get("/api/forecast?months=2").json()["warnings"]
    assert any("Euro top-up" in w and "EUR/GBP" in w for w in warnings)


def test_a_new_flow_takes_the_general_currency_by_default(client):
    client.put("/api/settings/currency", json={"currency": "EUR"})
    acct = make_account(client, "Euro savings", "savings", currency="EUR")
    euro_flow(client, acct)  # no currency given
    assert client.get("/api/flows").json()[0]["currency"] == "EUR"
