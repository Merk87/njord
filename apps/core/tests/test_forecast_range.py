"""GET /forecast `low` and `high`: the same projection with every growth rate one point lower and
higher, never below the floors the engine keeps (-100% a year for growth, 0% for a savings rate)."""

from datetime import date

from api_helpers import make_account

TODAY = date.today()


def savings(client, balance="1000.00", name="Saver"):
    acct = make_account(client, name, "savings")
    r = client.post(
        "/api/snapshots",
        json={"account_id": acct["id"], "as_of": TODAY.isoformat(), "amount": balance},
    )
    assert r.status_code == 201, r.text
    return acct


def growth(client, acct, rate):
    r = client.put(f"/api/forecast/assumptions/{acct['id']}", json={"growth": rate})
    assert r.status_code == 200, r.text


def forecast(client, months=1):
    r = client.get(f"/api/forecast?months={months}")
    assert r.status_code == 200, r.text
    return r.json()


def test_the_range_moves_every_growth_rate_one_point_down_and_up(client):
    growth(client, savings(client), "12")
    data = forecast(client)
    # 1,000.00 a year at 12%, 11% and 13%, one month: 10.00, 9.17 and 10.83 (half-even).
    assert [p["net_worth"] for p in data["series"]] == [100_000, 101_000]
    assert [p["net_worth"] for p in data["low"]] == [100_000, 100_917]
    assert [p["net_worth"] for p in data["high"]] == [100_000, 101_083]


def test_the_range_has_the_shape_and_dates_of_the_series(client):
    savings(client)  # no assumption: 0%, so the range is -1% to +1%
    data = forecast(client, months=6)
    for key in ("low", "high"):
        assert [p["date"] for p in data[key]] == [p["date"] for p in data["series"]]
        assert all(set(p) == {"date", "assets", "liabilities", "net_worth"} for p in data[key])
    assert data["low"][-1]["net_worth"] < data["series"][-1]["net_worth"]
    assert data["high"][-1]["net_worth"] > data["series"][-1]["net_worth"]


def test_growth_never_goes_below_minus_one_hundred_percent(client):
    growth(client, savings(client), "-100")
    data = forecast(client, months=2)
    assert data["low"] == data["series"]  # -101% would turn the balance negative
    assert data["high"][-1]["net_worth"] > data["series"][-1]["net_worth"]


def test_a_savings_rate_never_goes_below_zero(client):
    acct = savings(client)
    r = client.post(
        f"/api/savings/{acct['id']}/terms",
        json={"effective_from": "2020-01-01", "rate": "0.50"},
    )
    assert r.status_code == 201, r.text
    data = forecast(client, months=12)
    assert [p["net_worth"] for p in data["low"]] == [100_000] * 13  # 0.50% - 1 point stops at 0%
    assert data["series"][-1]["net_worth"] == 100_500  # 0.50% AER over a year
    assert data["high"][-1]["net_worth"] == 101_500  # 1.50%


def test_debts_and_flows_are_the_same_in_every_line(client):
    acct = savings(client)
    r = client.post(
        "/api/flows",
        json={
            "name": "Top-up",
            "direction": "in",
            "amount": "100.00",
            "currency": "GBP",
            "frequency": "monthly",
            "day": 1,
            "start_date": "2020-01-01",
            "account_id": acct["id"],
        },
    )
    assert r.status_code == 201, r.text
    card = make_account(client, "Card", "credit_card")
    client.post(
        "/api/snapshots",
        json={"account_id": card["id"], "as_of": TODAY.isoformat(), "amount": "250.00"},
    )
    data = forecast(client, months=3)
    for key in ("low", "high"):
        assert [p["liabilities"] for p in data[key]] == [p["liabilities"] for p in data["series"]]
