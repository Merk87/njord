from datetime import date

import pytest

from njord.accounts.service import (
    close_account,
    create_account,
    create_institution,
    create_member,
)
from njord.ledger.snapshots import add_snapshot, set_fx_rate
from njord.models import AppMeta
from njord.money import parse_rate
from njord.reporting.overview import build_overview
from njord.reporting.views import UnknownView

JAN31, FEB28 = date(2026, 1, 31), date(2026, 2, 28)


@pytest.fixture
def world(session):
    """Hand-computed household. See the expected numbers in the tests below."""
    alex = create_member(session, "Alex")
    sam = create_member(session, "Sam")
    bank = create_institution(session, "Bank")

    def acct(name, type_, currency, owners):
        return create_account(
            session,
            institution_id=bank.id,
            name=name,
            type=type_,
            currency=currency,
            owners=owners,
        )

    a = {
        "current": acct("Alex Current", "current", "GBP", {alex.id: 10000}),
        "savings": acct("Joint Savings", "savings", "GBP", {alex.id: 5000, sam.id: 5000}),
        "card": acct("Joint Card", "credit_card", "GBP", {alex.id: 5000, sam.id: 5000}),
        "usd": acct("Sam USD", "investment", "USD", {sam.id: 10000}),
        "house": acct("House", "property", "GBP", {alex.id: 6000, sam.id: 4000}),
        "mortgage": acct("Mortgage", "mortgage", "GBP", {alex.id: 6000, sam.id: 4000}),
    }
    a["card"].opened_on = date(2026, 2, 1)  # a new account in February, not a gap in January
    snaps = [
        ("current", JAN31, 100_000),
        ("current", FEB28, 200_000),
        ("savings", JAN31, 1_000_000),
        ("savings", FEB28, 1_000_101),  # odd minor units
        ("card", FEB28, 40_000),
        ("usd", JAN31, 100_000),
        ("usd", FEB28, 200_000),
        ("house", JAN31, 30_000_000),
        ("mortgage", JAN31, 20_000_000),
        ("mortgage", FEB28, 19_900_000),
    ]
    for key, day, amount in snaps:
        add_snapshot(session, a[key].id, day, amount, "manual")
    set_fx_rate(session, date(2026, 1, 1), "USD", "GBP", parse_rate("0.80"), "manual")
    set_fx_rate(session, date(2026, 2, 15), "USD", "GBP", parse_rate("0.75"), "manual")
    session.commit()
    return {"alex": alex, "sam": sam, "accounts": a}


def overview(session, view="household", start=JAN31, end=FEB28):
    return build_overview(session, view=view, start=start, end=end)


def test_household_kpis(session, world):
    k = overview(session).kpis
    assert k.assets == 31_350_101
    assert k.liabilities == 19_940_000
    assert k.net_worth == 11_410_101
    assert k.liquid_net_worth == 1_310_101
    assert k.change_vs_previous_month == 230_101  # vs 31 Jan (11_180_000)


def test_series_points_use_the_rate_in_force_on_each_date(session, world):
    series = overview(session).series
    assert [(p.date, p.assets, p.liabilities, p.net_worth) for p in series] == [
        (JAN31, 31_180_000, 20_000_000, 11_180_000),
        (FEB28, 31_350_101, 19_940_000, 11_410_101),
    ]


def test_series_includes_start_month_ends_and_end(session, world):
    series = overview(session, start=date(2026, 1, 1), end=date(2026, 2, 20)).series
    assert [p.date for p in series] == [date(2026, 1, 1), JAN31, date(2026, 2, 20)]
    assert series[0].net_worth == 0  # before the first snapshot: nothing counted, no error


def test_member_views_split_with_exact_remainders(session, world):
    alex = overview(session, f"member:{world['alex'].id}").kpis
    sam = overview(session, f"member:{world['sam'].id}").kpis
    assert (alex.assets, alex.liabilities, alex.net_worth) == (18_700_051, 11_960_000, 6_740_051)
    assert (sam.assets, sam.liabilities, sam.net_worth) == (12_650_050, 7_980_000, 4_670_050)
    assert alex.net_worth + sam.net_worth == overview(session).kpis.net_worth


def test_joint_view_counts_only_multi_owner_accounts_at_full_value(session, world):
    k = overview(session, "joint").kpis
    assert (k.assets, k.liabilities, k.net_worth) == (31_000_101, 19_940_000, 11_060_101)


def test_allocation_by_type(session, world):
    items = {(i.type, i.kind): i.amount for i in overview(session).allocation}
    assert items == {
        ("current", "asset"): 200_000,
        ("savings", "asset"): 1_000_101,
        ("investment", "asset"): 150_000,
        ("property", "asset"): 30_000_000,
        ("credit_card", "liability"): 40_000,
        ("mortgage", "liability"): 19_900_000,
    }


def test_liquidity_split_sums_to_net_worth(session, world):
    ov = overview(session)
    assert ov.liquidity.liquid == 1_310_101
    assert ov.liquidity.illiquid == 10_100_000
    assert ov.liquidity.liquid + ov.liquidity.illiquid == ov.kpis.net_worth


def test_currency_exposure_in_gbp(session, world):
    exposure = {i.currency: i.amount_gbp for i in overview(session).currency_exposure}
    assert exposure == {"GBP": 11_260_101, "USD": 150_000}


def test_account_rows_and_sparklines(session, world):
    rows = {r.name: r for r in overview(session).accounts}
    savings = rows["Joint Savings"]
    assert (savings.native_balance, savings.gbp_balance) == (1_000_101, 1_000_101)
    assert savings.sparkline == [1_000_000, 1_000_101]
    assert savings.last_as_of == FEB28 and savings.stale is False
    usd = rows["Sam USD"]
    assert (usd.native_balance, usd.gbp_balance, usd.currency) == (200_000, 150_000, "USD")
    assert usd.sparkline == [80_000, 150_000]
    assert rows["Joint Card"].sparkline == [None, 40_000]  # no snapshot yet on 31 Jan


def test_member_account_rows_are_share_weighted(session, world):
    rows = {r.name: r for r in overview(session, f"member:{world['alex'].id}").accounts}
    assert "Sam USD" not in rows
    assert rows["Joint Savings"].gbp_balance == 500_051
    assert rows["House"].gbp_balance == 18_000_000


def test_stale_balances_are_flagged_and_listed(session, world):
    ov = overview(session, end=date(2026, 4, 30))
    house = next(r for r in ov.accounts if r.name == "House")
    assert house.stale is True
    assert any(w.code == "stale" and w.account_id == house.account_id for w in ov.warnings)


def test_missing_fx_excludes_the_account_with_a_warning(session, world):
    ov = build_overview(session, view="household", start=date(2025, 12, 1), end=date(2025, 12, 31))
    assert ov.kpis.net_worth == 0
    # Move the USD rates out of reach: a fresh account in EUR has no rate at all
    bank = create_institution(session, "Euro Bank")
    eur = create_account(
        session,
        institution_id=bank.id,
        name="Euro Savings",
        type="savings",
        currency="EUR",
        member_ids=[world["alex"].id],
    )
    add_snapshot(session, eur.id, JAN31, 500_000, "manual")
    ov = overview(session)
    assert ov.kpis.net_worth == 11_410_101  # EUR account not silently converted or dropped
    warning = next(w for w in ov.warnings if w.code == "missing_fx")
    assert warning.account_id == eur.id
    row = next(r for r in ov.accounts if r.account_id == eur.id)
    assert row.native_balance == 500_000 and row.gbp_balance is None


def test_account_without_any_snapshot_warns(session, world):
    bank = create_institution(session, "Empty Bank")
    acc = create_account(
        session,
        institution_id=bank.id,
        name="Empty",
        type="savings",
        currency="GBP",
        member_ids=[world["alex"].id],
    )
    ov = overview(session)
    assert any(w.code == "no_snapshot" and w.account_id == acc.id for w in ov.warnings)


def test_overdrawn_asset_reduces_assets(session, world):
    acc = world["accounts"]["current"]
    add_snapshot(session, acc.id, date(2026, 3, 31), -50_000, "manual")
    ov = overview(session, end=date(2026, 3, 31))
    assert ov.kpis.assets == 31_350_101 - 200_000 - 50_000
    assert ov.kpis.net_worth == 11_410_101 - 250_000


def test_credit_card_in_credit_increases_net_worth(session, world):
    card = world["accounts"]["card"]
    add_snapshot(session, card.id, date(2026, 3, 31), -10_000, "manual")
    ov = overview(session, end=date(2026, 3, 31))
    assert ov.kpis.liabilities == 19_940_000 - 40_000 - 10_000
    allocation = {i.type: i.amount for i in ov.allocation}
    assert allocation["credit_card"] == -10_000


def test_closed_account_appears_in_history_but_not_after_closing(session, world):
    bank = create_institution(session, "Old Bank")
    old = create_account(
        session,
        institution_id=bank.id,
        name="Old",
        type="current",
        currency="GBP",
        member_ids=[world["alex"].id],
    )
    add_snapshot(session, old.id, JAN31, 5_000, "manual")
    close_account(session, old.id, date(2026, 2, 15))
    ov = overview(session)
    assert [p.net_worth for p in ov.series] == [11_185_000, 11_410_101]
    assert all(r.name != "Old" for r in ov.accounts)


def test_history_is_unchanged_by_a_later_fx_rate(session, world):
    before = overview(session)
    set_fx_rate(session, date(2026, 3, 1), "USD", "GBP", parse_rate("0.10"), "manual")
    assert overview(session) == before


def test_demo_flag_comes_from_app_meta(session, world):
    assert overview(session).is_demo is False
    session.add(AppMeta(key="data_origin", value="demo"))
    session.commit()
    assert overview(session).is_demo is True


def test_unknown_view_and_bad_range(session, world):
    for bad in ["member:999", "member:x", "nonsense", ""]:
        with pytest.raises(UnknownView):
            overview(session, bad)
    with pytest.raises(ValueError):
        overview(session, start=FEB28, end=JAN31)


def test_history_reports_an_account_left_out_for_lack_of_a_rate(session):
    alex = create_member(session, "Alex")
    bank = create_institution(session, "Bank")
    gbp = create_account(
        session,
        institution_id=bank.id,
        name="Pounds",
        type="current",
        currency="GBP",
        member_ids=[alex.id],
    )
    usd = create_account(
        session,
        institution_id=bank.id,
        name="Dollars",
        type="current",
        currency="USD",
        member_ids=[alex.id],
    )
    for day in (date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31)):
        add_snapshot(session, gbp.id, day, 100_000, "manual")
        add_snapshot(session, usd.id, day, 100_000, "manual")
    set_fx_rate(session, date(2026, 3, 15), "USD", "GBP", parse_rate("0.8"), "manual")
    session.commit()
    ov = build_overview(session, view="household", start=date(2026, 1, 31), end=date(2026, 3, 31))
    assert [p.net_worth for p in ov.series] == [100_000, 100_000, 180_000]
    warnings = [w for w in ov.warnings if w.code == "missing_fx"]
    assert [w.account_id for w in warnings] == [
        usd.id
    ]  # one warning, even though the end date is fine
    assert "2026-01-31" in warnings[0].detail and "2 dates" in warnings[0].detail


def test_a_missing_rate_at_the_end_date_is_reported_once(session, world):
    bank = create_institution(session, "Euro Bank")
    eur = create_account(
        session,
        institution_id=bank.id,
        name="Euros",
        type="savings",
        currency="EUR",
        member_ids=[world["alex"].id],
    )
    add_snapshot(session, eur.id, JAN31, 500_000, "manual")
    add_snapshot(session, eur.id, FEB28, 600_000, "manual")
    warnings = [w for w in overview(session).warnings if w.code == "missing_fx"]
    assert [w.account_id for w in warnings] == [eur.id]


def test_absurd_date_ranges_are_refused(session, world):
    with pytest.raises(ValueError):
        build_overview(session, view="household", start=date(1900, 1, 1), end=date(2026, 2, 28))


def test_each_account_row_says_whether_it_counts_as_liquid_and_the_rows_add_up(session, world):
    ov = overview(session)
    signed = [
        (r.gbp_balance if r.kind == "asset" else -r.gbp_balance)
        for r in ov.accounts
        if r.liquid and r.gbp_balance is not None
    ]
    assert sum(signed) == ov.kpis.liquid_net_worth
    assert {r.type for r in ov.accounts if not r.liquid} >= {"property", "mortgage"}


# --- independent review (2026-12-01) -------------------------------------------------------


@pytest.mark.parametrize(
    ("end", "expected"),
    [
        (date(2026, 3, 29), date(2026, 2, 28)),  # February has no 29th (or 30th) this year
        (date(2026, 3, 30), date(2026, 2, 28)),
        (date(2028, 3, 30), date(2028, 2, 29)),
        (date(2026, 3, 31), date(2026, 2, 28)),  # a month end maps to a month end
        (date(2026, 5, 15), date(2026, 4, 15)),
        (date(2026, 1, 10), date(2025, 12, 10)),
    ],
)
def test_the_previous_month_point_exists_for_every_day_of_the_month(end, expected):
    from njord.reporting.overview import _previous_month_point

    assert _previous_month_point(end) == expected
