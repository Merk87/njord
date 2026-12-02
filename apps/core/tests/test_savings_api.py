from datetime import date, timedelta

from api_helpers import make_account


def snap(client, acct, on, amount):
    r = client.post(
        "/api/snapshots", json={"account_id": acct["id"], "as_of": on, "amount": amount}
    )
    assert r.status_code == 201, r.text


def term(client, acct, frm="2026-01-01", rate="4.00", until=None):
    body = {"effective_from": frm, "rate": rate, "fixed_until": until}
    return client.post(f"/api/savings/{acct['id']}/terms", json=body)


def row(client, acct):
    return next(r for r in client.get("/api/savings").json() if r["account_id"] == acct["id"])


def test_savings_and_cash_isa_accounts_are_listed_without_any_term(client):
    isa = make_account(client, "Cash ISA", "cash_isa")
    make_account(client, "Current", "current")
    make_account(client, "Shares ISA", "stocks_isa")
    ids = [r["account_id"] for r in client.get("/api/savings").json()]
    assert ids == [isa["id"]]


def test_a_fixed_rate_shows_its_end_date_and_the_days_left(client):
    acct = make_account(client, "Fixed saver", "savings")
    soon = (date.today() + timedelta(days=30)).isoformat()
    assert term(client, acct, "2026-01-01", "4.1", soon).status_code == 201
    r = row(client, acct)
    assert r["current"]["rate"] == "4.10" and r["current"]["fixed_until"] == soon
    assert r["current"]["days_left"] == 30 and r["maturing_soon"] is True


def test_interest_since_the_last_balance_is_an_estimate_not_a_balance(client):
    acct = make_account(client, "Fixed saver", "savings")
    start = (date.today() - timedelta(days=100)).isoformat()
    snap(client, acct, start, "10,000.00")
    term(client, acct, start, "4.00")
    r = row(client, acct)
    assert r["balance"]["amount_minor"] == 1_000_000 and r["balance"]["as_of"] == start
    assert 10_000 < r["accrued_minor"] < 12_000  # 100 days at 4% on 10,000.00 is about 108.00
    assert r["estimated_minor"] == r["balance"]["amount_minor"] + r["accrued_minor"]
    assert r["is_estimate"] is True


def test_no_term_means_no_estimate(client):
    acct = make_account(client, "Fixed saver", "savings")
    snap(client, acct, "2026-01-01", "1,000.00")
    r = row(client, acct)
    assert r["accrued_minor"] == 0 and r["current"] is None


def test_a_rate_is_validated(client):
    acct = make_account(client, "Fixed saver", "savings")
    assert term(client, acct, rate="abc").status_code == 422
    assert term(client, acct, rate="150").status_code == 422
    assert term(client, acct, "2026-05-01", "4", "2026-04-01").status_code == 422  # ends first
    assert term(client, acct).status_code == 201
    assert term(client, acct).status_code == 422  # same start date again


def test_only_an_asset_account_can_have_a_savings_rate(client):
    mortgage = make_account(client, "Home", "mortgage")
    assert term(client, mortgage).status_code == 422


def test_a_term_can_be_deleted_and_the_later_term_takes_over(client):
    acct = make_account(client, "Fixed saver", "savings")
    term(client, acct, "2026-01-01", "4.00", "2026-06-30")
    term(client, acct, "2026-07-01", "3.00")
    terms = row(client, acct)["terms"]
    assert [t["rate"] for t in terms] == ["4.00", "3.00"]
    assert client.delete(f"/api/savings/{acct['id']}/terms/{terms[1]['id']}").status_code == 204
    assert [t["rate"] for t in row(client, acct)["terms"]] == ["4.00"]
