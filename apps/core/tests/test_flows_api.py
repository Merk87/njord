from datetime import date

from api_helpers import make_account

from njord.flows.service import occurrences
from njord.models import ScheduledFlow


def flow(**kw):
    base = dict(
        id=1,
        name="x",
        direction="in",
        amount_minor=100,
        currency="GBP",
        frequency="monthly",
        day=15,
        start_date=date(2026, 1, 1),
        end_date=None,
        account_id=None,
    )
    base.update(kw)
    return ScheduledFlow(**base)


def test_monthly_occurrences_respect_start_end_and_day():
    f = flow(start_date=date(2026, 1, 20), end_date=date(2026, 4, 10))
    got = occurrences(f, "2026-01", "2026-06")
    assert [d.isoformat() for _, d in got] == [
        "2026-02-15",
        "2026-03-15",
    ]  # Jan 15 is before the start, Apr 15 after the end


def test_quarterly_and_annual_occurrences_count_from_the_start_month():
    q = flow(frequency="quarterly", start_date=date(2026, 2, 1))
    assert [p for p, _ in occurrences(q, "2026-01", "2026-12")] == [
        "2026-02",
        "2026-05",
        "2026-08",
        "2026-11",
    ]
    a = flow(frequency="annual", start_date=date(2026, 3, 1))
    assert [p for p, _ in occurrences(a, "2026-01", "2028-12")] == ["2026-03", "2027-03", "2028-03"]


def body(**kw):
    base = {
        "name": "Rent received",
        "direction": "in",
        "amount": "650.00",
        "currency": "GBP",
        "frequency": "monthly",
        "day": 1,
        "start_date": "2026-01-01",
        "end_date": None,
        "account_id": None,
        "owners": None,
    }
    base.update(kw)
    return base


def test_income_that_appears_in_no_account_needs_owner_shares(client):
    members = client.get("/api/members").json()
    bad = client.post("/api/flows", json=body())
    assert bad.status_code == 422
    owners = [{"member_id": m["id"], "share_bp": 5000} for m in members]
    ok = client.post("/api/flows", json=body(owners=owners))
    assert ok.status_code == 201, ok.text
    row = client.get("/api/flows").json()[0]
    assert row["name"] == "Rent received" and row["account_id"] is None
    assert row["amount_minor"] == 65_000 and row["monthly_equivalent_minor"] == 65_000
    assert sum(o["share_bp"] for o in row["owners"]) == 10_000


def test_shares_must_total_one_hundred_percent(client):
    members = client.get("/api/members").json()
    owners = [{"member_id": members[0]["id"], "share_bp": 6000}]
    assert client.post("/api/flows", json=body(owners=owners)).status_code == 422


def test_a_flow_into_an_account_uses_its_owners_and_currency(client):
    acct = make_account(client, "Tidewell", "savings")
    ok = client.post(
        "/api/flows", json=body(name="Tidewell top-up", amount="300", account_id=acct["id"])
    )
    assert ok.status_code == 201, ok.text
    wrong = client.post("/api/flows", json=body(account_id=acct["id"], currency="USD"))
    assert wrong.status_code == 422
    card = make_account(client, "Card", "credit_card")
    assert client.post("/api/flows", json=body(account_id=card["id"])).status_code == 422


def test_validation(client):
    members = client.get("/api/members").json()
    owners = [{"member_id": members[0]["id"], "share_bp": 10000}]
    for patch in (
        {"amount": "0"},
        {"amount": "-5"},
        {"frequency": "weekly"},
        {"direction": "sideways"},
        {"day": 31},
        {"end_date": "2025-12-31"},
    ):
        assert client.post("/api/flows", json=body(owners=owners, **patch)).status_code == 422, (
            patch
        )


def test_actual_amounts_replace_the_plan_for_a_month(client):
    members = client.get("/api/members").json()
    owners = [{"member_id": members[0]["id"], "share_bp": 10000}]
    fid = client.post("/api/flows", json=body(owners=owners)).json()["id"]
    r = client.put(f"/api/flows/{fid}/entries/2026-10", json={"amount": "600.00"})
    assert r.status_code == 200
    recent = client.get("/api/flows").json()[0]["recent"]
    entry = next(x for x in recent if x["period"] == "2026-10")
    assert entry["actual_minor"] == 60_000 and entry["planned_minor"] == 65_000
    assert client.put(f"/api/flows/{fid}/entries/2026-13", json={"amount": "1"}).status_code == 422
    assert client.delete(f"/api/flows/{fid}/entries/2026-10").status_code == 204
    assert client.delete(f"/api/flows/{fid}").status_code == 204
    assert client.get("/api/flows").json() == []
