import json
from datetime import UTC, datetime

from api_helpers import make_account

TODAY = "2026-11-30"


def stamp(y, m, d):
    return int(datetime(y, m, d, 14, 30, tzinfo=UTC).timestamp())


def chart(closes):
    days = sorted(closes)
    return json.dumps(
        {
            "chart": {
                "result": [
                    {
                        "meta": {"currency": "USD", "gmtoffset": -18000},
                        "timestamp": [stamp(*d) for d in days],
                        "indicators": {"quote": [{"close": [closes[d] for d in days]}]},
                    }
                ]
            }
        }
    )


def fx(client, on, rate):
    r = client.post(
        "/api/fx-rates", json={"as_of": on, "base": "USD", "quote": "GBP", "rate": rate}
    )
    assert r.status_code == 201, r.text


def shares_account(client):
    return make_account(client, "Match shares", "investment", currency="USD")


def position(client, account, shares="10", on="2026-09-01", ticker="ACME", kind=None, **extra):
    body = {"account_id": account["id"], "ticker": ticker, "as_of": on, "shares": shares, **extra}
    if kind:
        body["kind"] = kind
    return client.post("/api/markets/positions", json=body)


def test_a_position_is_added_listed_and_removed(client):
    acct = shares_account(client)
    r = position(client, acct, "12.5")
    assert r.status_code == 201, r.text
    listed = client.get(f"/api/markets?as_of={TODAY}").json()["positions"]
    assert [(p["ticker"], p["shares"], p["as_of"]) for p in listed] == [
        ("ACME", "12.5", "2026-09-01")
    ]
    assert client.delete(f"/api/markets/positions/{r.json()['id']}").status_code == 204
    assert client.get(f"/api/markets?as_of={TODAY}").json()["positions"] == []


def test_a_bad_ticker_or_share_count_is_refused(client):
    acct = shares_account(client)
    assert position(client, acct, ticker="no way").status_code == 422
    assert position(client, acct, shares="lots").status_code == 422


def test_refreshing_values_the_holding_in_dollars_and_pounds(client, app):
    acct = shares_account(client)
    position(client, acct, "10")
    fx(client, "2026-11-26", "0.76")
    app.state.market_get = lambda url: chart({(2026, 10, 30): 40.0, (2026, 11, 26): 42.12})
    r = client.post("/api/markets/refresh")
    assert r.status_code == 200 and r.json()["errors"] == []
    holding = client.get(f"/api/markets?as_of={TODAY}").json()["holdings"][0]
    assert (holding["ticker"], holding["shares"], holding["price"], holding["price_on"]) == (
        "ACME",
        "10",
        "42.12",
        "2026-11-26",
    )
    assert holding["value_minor"] == 42_120 and holding["currency"] == "USD"
    assert holding["value_reporting_minor"] == 32_011  # 421.20 USD x 0.76, half-even
    assert [(p["date"], p["price"]) for p in holding["series"]] == [
        ("2026-10-30", "40"),
        ("2026-11-26", "42.12"),
    ]
    # the value reaches net worth like any other balance
    ov = client.get("/api/reports/overview").json()
    assert any(a["account_id"] == acct["id"] and a["gbp_balance"] == 32_011 for a in ov["accounts"])


def test_a_refresh_that_fails_says_so_and_changes_nothing(client, app):
    from njord.markets.prices import MarketError

    acct = shares_account(client)
    position(client, acct, "10")

    def down(url):
        raise MarketError("could not reach the price service")

    app.state.market_get = down
    r = client.post("/api/markets/refresh")
    assert r.status_code == 200
    assert r.json()["errors"] == ["ACME: could not reach the price service"]
    assert client.get(f"/api/markets?as_of={TODAY}").json()["holdings"] == []


def csv_rows(account, rows):
    head = "Number,Date,Account,Amount,Subcategory,Memo\r\n"
    return head + "".join(
        f"{i},{d},{account},{amt},,{memo}\r\n" for i, (d, amt, memo) in enumerate(rows)
    )


def test_a_foreign_cash_account_is_tracked_day_by_day_with_the_effect_of_the_rate(client):
    usd = make_account(client, "Dollar staging", "current", currency="USD")
    r = client.post(
        f"/api/imports/transactions/commit?account_id={usd['id']}",
        files={
            "file": (
                "x.csv",
                csv_rows(
                    "Revolut USD", [("16/11/2026", "12000.00", "Payment from SOMEONE")]
                ).encode(),
                "text/csv",
            )
        },
    )
    assert r.status_code == 200, r.text
    for on, amount in (("2026-10-31", "0.00"), ("2026-11-30", "12000.00")):
        assert (
            client.post(
                "/api/snapshots", json={"account_id": usd["id"], "as_of": on, "amount": amount}
            ).status_code
            == 201
        )
    fx(client, "2026-11-16", "0.76")
    fx(client, "2026-11-30", "0.7629")
    row = client.get(f"/api/markets?as_of={TODAY}&days=30").json()["foreign"][0]
    assert (row["name"], row["currency"], row["native_minor"]) == (
        "Dollar staging",
        "USD",
        1_200_000,
    )
    assert row["reporting_minor"] == 915_480 and row["rate"] == "0.7629"
    by_day = {p["date"]: p for p in row["series"]}
    assert by_day["2026-11-10"]["native_minor"] == 0
    assert by_day["2026-11-20"]["native_minor"] == 1_200_000
    assert by_day["2026-11-20"]["reporting_minor"] == 912_000  # at the 16 Nov rate, still in force
    assert row["since"] == "2026-11-16"
    assert row["fx_effect_minor"] == 3_480  # 915,480 now against 912,000 at the 16 Nov rate


def test_a_pound_account_and_a_shares_account_are_not_listed_as_foreign_cash(client, app):
    make_account(client, "Pounds", "current")
    acct = shares_account(client)
    position(client, acct, "10")
    assert client.get(f"/api/markets?as_of={TODAY}").json()["foreign"] == []


def test_open_market_shares_and_rsus_are_listed_apart_and_upcoming_vests_are_shown(client, app):
    acct = shares_account(client)
    position(client, acct, "10", "2026-09-01")  # open market, the default
    position(client, acct, "20", "2026-09-01", kind="rsu")
    position(client, acct, "30", "2027-03-01", kind="rsu")  # 30 more vest next March
    fx(client, "2026-11-26", "0.76")
    app.state.market_get = lambda url: chart({(2026, 10, 30): 40.0, (2026, 11, 26): 42.12})
    client.post("/api/markets/refresh")
    data = client.get(f"/api/markets?as_of={TODAY}").json()
    by_kind = {h["kind"]: h for h in data["holdings"]}
    assert set(by_kind) == {"open_market", "rsu"}
    assert by_kind["open_market"]["shares"] == "10" and by_kind["open_market"]["upcoming"] == []
    rsu = by_kind["rsu"]
    assert rsu["shares"] == "20" and rsu["value_minor"] == 84_240
    assert rsu["upcoming"] == [
        {"on": "2027-03-01", "shares": "50", "added": "30", "value_minor": 126_360}  # 30 x 42.12
    ]
    assert {(p["kind"], p["shares"]) for p in data["positions"]} == {
        ("open_market", "10"),
        ("rsu", "20"),
        ("rsu", "30"),
    }
    ov = client.get("/api/reports/overview").json()
    held = next(a for a in ov["accounts"] if a["account_id"] == acct["id"])
    assert held["gbp_balance"] == 96_034  # 10 + 20 shares vested: 30 x 42.12 x 0.76


def test_a_sale_is_listed_as_negative_shares(client):
    acct = shares_account(client)
    position(client, acct, "10", "2026-09-01")
    assert position(client, acct, "4", "2026-10-01", side="sell").status_code == 201
    assert position(client, acct, "40", "2026-10-02", side="sell").status_code == 422
    shown = {
        (p["as_of"], p["shares"])
        for p in client.get(f"/api/markets?as_of={TODAY}").json()["positions"]
    }
    assert shown == {("2026-09-01", "10"), ("2026-10-01", "-4")}


def test_cost_and_gain_use_the_price_paid_or_that_days_close_and_the_rate_of_that_day(client, app):
    acct = make_account(client, "ACME RSUs", "investment", currency="GBP")
    position(client, acct, "10", "2026-10-30", kind="rsu", price="30")  # worth 300 USD when vested
    position(client, acct, "10", "2026-11-26", kind="rsu")  # price left out: that day's close
    fx(client, "2026-10-30", "0.80")
    fx(client, "2026-11-26", "0.76")
    app.state.market_get = lambda url: chart({(2026, 10, 30): 40.0, (2026, 11, 26): 42.12})
    client.post("/api/markets/refresh")
    h = client.get(f"/api/markets?as_of={TODAY}").json()["holdings"][0]
    assert (h["currency"], h["shares"]) == ("USD", "20")
    assert h["value_minor"] == 84_240 and h["value_reporting_minor"] == 64_022  # 842.40 USD x 0.76
    assert h["cost_minor"] == 30_000 + 42_120  # 300 paid, 421.20 at that day's close
    assert h["cost_reporting_minor"] == 24_000 + 32_011  # each lot at the rate of its own day
    assert h["gain_minor"] == 84_240 - 72_120 and h["gain_reporting_minor"] == 64_022 - 56_011
    assert h["cost_estimated"] is True


def test_a_sale_reduces_the_cost_by_the_average_paid(client, app):
    acct = shares_account(client)
    position(client, acct, "10", "2026-09-01", price="30")
    position(client, acct, "10", "2026-09-02", price="40")
    position(client, acct, "10", "2026-10-01", side="sell", price="50")  # sells a third of the 20
    fx(client, "2026-11-26", "0.76")
    app.state.market_get = lambda url: chart(
        {(2026, 9, 1): 30.0, (2026, 9, 2): 40.0, (2026, 11, 26): 42.12}
    )
    client.post("/api/markets/refresh")
    h = client.get(f"/api/markets?as_of={TODAY}").json()["holdings"][0]
    assert h["shares"] == "10"
    assert h["cost_minor"] == 35_000  # average 35 a share on the 10 still held
    assert h["cost_estimated"] is False


def test_rsus_that_have_not_vested_yet_are_tracked_before_any_share_is_owned(client, app):
    acct = shares_account(client)
    position(client, acct, "30", "2027-03-01", kind="rsu")
    position(client, acct, "20", "2027-06-01", kind="rsu")
    app.state.market_get = lambda url: chart({(2026, 11, 26): 42.12})
    r = client.post("/api/markets/refresh")
    assert r.json()["errors"] == []
    h = client.get(f"/api/markets?as_of={TODAY}").json()["holdings"][0]
    assert (h["kind"], h["shares"], h["value_minor"]) == ("rsu", "0", 0)
    assert [(u["on"], u["added"]) for u in h["upcoming"]] == [
        ("2027-03-01", "30"),
        ("2027-06-01", "20"),
    ]
    assert h["unvested_shares"] == "50"
    assert h["unvested_value_minor"] == 210_600  # 50 x 42.12
    # nothing unvested is worth anything to the account yet
    ov = client.get("/api/reports/overview").json()
    assert not any(a["account_id"] == acct["id"] and a["gbp_balance"] for a in ov["accounts"])


def test_the_package_against_its_grant_price_is_shown_for_rsus(client, app):
    acct = shares_account(client)
    position(
        client, acct, "10", "2026-09-01", kind="rsu", grant_date="2026-03-01", grant_price="35"
    )
    position(
        client, acct, "30", "2027-03-01", kind="rsu", grant_date="2026-03-01", grant_price="35"
    )
    position(client, acct, "5", "2026-09-02", kind="rsu")  # no grant price known
    app.state.market_get = lambda url: chart({(2026, 11, 26): 42.12})
    client.post("/api/markets/refresh")
    h = client.get(f"/api/markets?as_of={TODAY}").json()["holdings"][0]
    assert h["grant_gain_minor"] == 40 * 712  # 40 shares with a grant price, 7.12 above it each
    listed = {
        (p["shares"], p["grant_date"], p["grant_price"])
        for p in client.get(f"/api/markets?as_of={TODAY}").json()["positions"]
    }
    assert ("10", "2026-03-01", "35") in listed and ("5", None, None) in listed


def test_open_market_holdings_have_no_grant_figure(client, app):
    acct = shares_account(client)
    position(client, acct, "10", "2026-09-01")
    app.state.market_get = lambda url: chart({(2026, 11, 26): 42.12})
    client.post("/api/markets/refresh")
    assert (
        client.get(f"/api/markets?as_of={TODAY}").json()["holdings"][0]["grant_gain_minor"] is None
    )


def test_an_open_market_lot_with_grant_details_is_refused(client):
    acct = shares_account(client)
    assert position(client, acct, "10", "2026-09-01", grant_price="30").status_code == 422


def test_each_holding_lists_its_lots_with_status_and_value_so_nothing_needs_a_second_table(
    client, app
):
    acct = shares_account(client)
    first = position(
        client,
        acct,
        "10",
        "2026-09-01",
        kind="rsu",
        price="30",
        grant_date="2026-03-01",
        grant_price="25",
    )
    position(
        client, acct, "30", "2027-03-01", kind="rsu", grant_date="2026-03-01", grant_price="25"
    )
    position(client, acct, "4", "2026-10-01", kind="rsu", side="sell")
    fx(client, "2026-11-26", "0.76")
    app.state.market_get = lambda url: chart({(2026, 11, 26): 42.12})
    client.post("/api/markets/refresh")
    h = client.get(f"/api/markets?as_of={TODAY}").json()["holdings"][0]
    by_date = {lot["on"]: lot for lot in h["lots"]}
    vest = by_date["2026-09-01"]
    assert vest["id"] == first.json()["id"]
    assert (vest["shares"], vest["vested"], vest["price"], vest["grant_price"]) == (
        "10",
        True,
        "30",
        "25",
    )
    assert vest["value_minor"] == 42_120
    future = by_date["2027-03-01"]
    assert (future["shares"], future["vested"], future["value_minor"]) == ("30", False, 126_360)
    sale = by_date["2026-10-01"]
    assert (sale["shares"], sale["value_minor"]) == ("-4", None)
    assert h["unvested_value_reporting_minor"] == 96_034  # 30 x 42.12 x 0.76


def test_the_page_summary_adds_what_is_owned_what_is_not_yet_and_the_foreign_cash(client, app):
    acct = shares_account(client)
    position(client, acct, "10", "2026-09-01", kind="rsu")
    position(client, acct, "30", "2027-03-01", kind="rsu")
    usd = make_account(client, "Dollar staging", "current", currency="USD")
    client.post(
        "/api/snapshots", json={"account_id": usd["id"], "as_of": "2026-11-30", "amount": "1000.00"}
    )
    fx(client, "2026-11-26", "0.76")
    app.state.market_get = lambda url: chart({(2026, 11, 26): 42.12})
    client.post("/api/markets/refresh")
    summary = client.get(f"/api/markets?as_of={TODAY}").json()["summary"]
    assert summary["owned_reporting_minor"] == 32_011  # 10 x 42.12 x 0.76
    assert summary["unvested_reporting_minor"] == 96_034
    assert summary["foreign_reporting_minor"] == 76_000
    assert summary["complete"] is True
    # What each account holds, added up here so the account page only shows it.
    assert summary["owned_by_account"] == [
        {"account_id": acct["id"], "owned_reporting_minor": 32_011, "complete": True}
    ]


def test_markets_follow_the_general_currency(client):
    pounds = make_account(client, "Pound current", "current")
    client.post(
        "/api/snapshots",
        json={"account_id": pounds["id"], "as_of": "2026-11-30", "amount": "100.00"},
    )
    assert client.get(f"/api/markets?as_of={TODAY}").json()["foreign"] == []
    client.post(
        "/api/fx-rates", json={"as_of": "2026-11-30", "base": "GBP", "quote": "EUR", "rate": "1.15"}
    )
    client.put("/api/settings/currency", json={"currency": "EUR"})
    m = client.get(f"/api/markets?as_of={TODAY}").json()
    assert m["reporting_currency"] == "EUR"
    row = m["foreign"][0]
    assert (row["name"], row["currency"], row["reporting_minor"]) == (
        "Pound current",
        "GBP",
        11_500,
    )
    assert m["summary"]["foreign_reporting_minor"] == 11_500
