"""GET /reports/overview for the redesign: the change over twelve months, each account's change
since the previous month, and the change of each account type ("What moved it")."""

from datetime import date

import pytest

from njord.accounts.service import create_account, create_institution, create_member
from njord.ledger.snapshots import add_snapshot
from njord.reporting.overview import build_overview

YEAR_AGO, JAN31, FEB28 = date(2025, 2, 28), date(2026, 1, 31), date(2026, 2, 28)


@pytest.fixture
def world(session):
    alex = create_member(session, "Alex")
    sam = create_member(session, "Sam")
    bank = create_institution(session, "Bank")

    def acct(name, type_, owners):
        return create_account(
            session, institution_id=bank.id, name=name, type=type_, currency="GBP", owners=owners
        )

    a = {
        "current": acct("Alex Current", "current", {alex.id: 10000}),
        "savings": acct("Joint Savings", "savings", {alex.id: 5000, sam.id: 5000}),
        "house": acct("House", "property", {alex.id: 6000, sam.id: 4000}),
        "mortgage": acct("Mortgage", "mortgage", {alex.id: 6000, sam.id: 4000}),
    }
    for key, values in {
        "current": (50_000, 100_000, 200_000),
        "savings": (500_001, 1_000_000, 1_000_101),
        "house": (29_000_000, 30_000_000, 30_000_000),
        "mortgage": (21_000_000, 20_000_000, 19_900_000),
    }.items():
        for day, amount in zip((YEAR_AGO, JAN31, FEB28), values, strict=True):
            add_snapshot(session, a[key].id, day, amount, "manual")
    session.commit()
    return {"alex": alex, "sam": sam, "accounts": a}


def overview(session, view="household", end=FEB28):
    return build_overview(session, view=view, start=min(date(2026, 1, 1), end), end=end)


def test_the_change_over_twelve_months_does_not_depend_on_the_range(session, world):
    ov = overview(session)
    # Now 31,200,101 - 19,900,000; then 29,550,001 - 21,000,000.
    assert ov.kpis.net_worth == 11_300_101
    assert ov.kpis.change_vs_12_months_ago == 11_300_101 - 8_550_001
    assert ov.kpis.change_vs_previous_month == 200_101
    assert ov.series[0].date == date(2026, 1, 1)  # the series starts long after a year ago


def test_each_account_has_its_change_since_the_previous_month(session, world):
    rows = {r.name: r.change_minor for r in overview(session).accounts}
    assert rows == {
        "Alex Current": 100_000,
        "Joint Savings": 101,
        "House": 0,
        "Mortgage": -100_000,  # owed less
    }


def test_each_account_type_has_its_change_for_what_moved_it(session, world):
    changes = [(c.type, c.kind, c.change_minor) for c in overview(session).changes_by_type]
    assert changes == [
        ("current", "asset", 100_000),
        ("savings", "asset", 101),
        ("property", "asset", 0),
        ("mortgage", "liability", -100_000),
    ]


def test_the_changes_follow_the_view_and_the_members_add_up(session, world):
    whole = overview(session)
    a = overview(session, f"member:{world['alex'].id}")
    s = overview(session, f"member:{world['sam'].id}")
    assert a.kpis.change_vs_12_months_ago + s.kpis.change_vs_12_months_ago == (
        whole.kpis.change_vs_12_months_ago
    )
    by = {v: {c.type: c.change_minor for c in o.changes_by_type} for v, o in (("a", a), ("s", s))}
    for c in whole.changes_by_type:
        assert by["a"].get(c.type, 0) + by["s"].get(c.type, 0) == c.change_minor, c.type
    # 1,000,101 split 50/50 gives Alex the odd penny: 500,051 - 500,000 and 500,050 - 500,000.
    assert (by["a"]["savings"], by["s"]["savings"]) == (51, 50)
    joint = {c.type for c in overview(session, "joint").changes_by_type}
    assert joint == {"savings", "property", "mortgage"}


def test_no_data_a_year_ago_gives_no_twelve_month_change(session, world):
    assert overview(session, end=date(2025, 6, 30)).kpis.change_vs_12_months_ago is None


def test_an_account_missing_last_month_withholds_the_changes(session, world):
    bank = world["accounts"]["current"].institution_id
    card = create_account(
        session,
        institution_id=bank,
        name="Card",
        type="credit_card",
        currency="GBP",
        owners={world["alex"].id: 10000},
    )
    add_snapshot(session, card.id, FEB28, 5_000, "manual")  # no balance at all on 31 January
    session.commit()
    ov = overview(session)
    assert ov.kpis.change_vs_previous_month is None
    assert all(c.change_minor is None for c in ov.changes_by_type)
    rows = {r.name: r.change_minor for r in ov.accounts}
    assert rows["Card"] is None and rows["Alex Current"] == 100_000


def test_the_api_returns_the_new_fields(client):
    from api_helpers import make_account

    acct = make_account(client, "Current", "current")
    for day, amount in (("2025-11-30", "10.00"), ("2026-10-31", "20.00"), ("2026-11-30", "50.00")):
        r = client.post(
            "/api/snapshots", json={"account_id": acct["id"], "as_of": day, "amount": amount}
        )
        assert r.status_code == 201, r.text
    body = client.get("/api/reports/overview?end=2026-11-30").json()
    assert body["kpis"]["change_vs_12_months_ago"] == 4_000
    assert body["accounts"][0]["change_minor"] == 3_000
    assert body["changes_by_type"] == [{"type": "current", "kind": "asset", "change_minor": 3_000}]
