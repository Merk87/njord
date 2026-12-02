from datetime import date

import pytest

from njord.accounts.service import create_account, create_institution, create_member
from njord.db import make_engine, session_scope
from njord.ledger.snapshots import SnapshotConflict, add_snapshot, balance_as_of
from njord.models import Base
from njord.reporting.overview import build_overview

D = date


@pytest.fixture
def session(tmp_path):
    engine = make_engine(tmp_path / "e.db")
    Base.metadata.create_all(engine)
    with session_scope(engine) as s:
        yield s


def _account(s, name="Save", type_="savings", opened_on=None):
    member = create_member(s, f"Owner {name}")
    inst = create_institution(s, f"Bank {name}")
    acct = create_account(
        s, institution_id=inst.id, name=name, type=type_, currency="GBP", owners={member.id: 10000}
    )
    acct.opened_on = opened_on
    return acct


def test_a_real_balance_replaces_an_estimate_on_the_same_date(session):
    a = _account(session)
    add_snapshot(session, a.id, D(2026, 1, 31), 500, "estimate")
    add_snapshot(session, a.id, D(2026, 1, 31), 700, "manual")
    point = balance_as_of(session, a.id, D(2026, 1, 31))
    assert (point.amount_minor, point.estimated) == (700, False)


def test_an_estimate_never_overrides_a_real_balance(session):
    a = _account(session)
    add_snapshot(session, a.id, D(2026, 1, 31), 700, "manual")
    add_snapshot(session, a.id, D(2026, 1, 31), 500, "estimate")
    point = balance_as_of(session, a.id, D(2026, 1, 31))
    assert (point.amount_minor, point.estimated) == (700, False)


def test_two_different_real_balances_still_conflict(session):
    a = _account(session)
    add_snapshot(session, a.id, D(2026, 1, 31), 700, "manual")
    with pytest.raises(SnapshotConflict):
        add_snapshot(session, a.id, D(2026, 1, 31), 800, "statement")


def test_the_series_flags_estimated_points_and_incomplete_ones(session):
    a = _account(session, "A")
    b = _account(session, "B")
    add_snapshot(session, a.id, D(2026, 1, 1), 1_000, "manual")
    add_snapshot(session, a.id, D(2026, 1, 31), 1_100, "estimate")
    add_snapshot(session, a.id, D(2026, 2, 28), 1_200, "manual")
    add_snapshot(session, b.id, D(2026, 2, 28), 500, "manual")
    overview = build_overview(session, view="household", start=D(2026, 1, 1), end=D(2026, 2, 28))
    flags = {p.date: (p.estimated, p.partial) for p in overview.series}
    assert flags[D(2026, 1, 1)] == (False, True)  # B has no balance yet
    assert flags[D(2026, 1, 31)] == (True, True)
    assert flags[D(2026, 2, 28)] == (False, False)  # both real and both present


def test_an_account_is_not_expected_before_it_was_opened(session):
    a = _account(session, "Old")
    b = _account(session, "New", opened_on=D(2026, 2, 1))
    add_snapshot(session, a.id, D(2026, 1, 1), 1_000, "manual")
    add_snapshot(session, b.id, D(2026, 2, 1), 0, "manual")
    overview = build_overview(session, view="household", start=D(2026, 1, 1), end=D(2026, 2, 1))
    assert {p.date: p.partial for p in overview.series} == {
        D(2026, 1, 1): False,
        D(2026, 1, 31): False,
        D(2026, 2, 1): False,
    }


def test_a_balance_dated_before_the_account_opened_is_ignored(session):
    b = _account(session, "New", opened_on=D(2026, 2, 1))
    add_snapshot(session, b.id, D(2026, 1, 15), 999, "estimate")
    overview = build_overview(session, view="household", start=D(2026, 1, 1), end=D(2026, 1, 31))
    assert overview.series[-1].assets == 0


def test_the_monthly_change_is_withheld_when_last_month_had_fewer_accounts(session):
    a = _account(session, "A")
    b = _account(session, "B")
    add_snapshot(session, a.id, D(2026, 1, 31), 1_000, "manual")
    add_snapshot(session, a.id, D(2026, 2, 28), 1_000, "manual")
    add_snapshot(session, b.id, D(2026, 2, 28), 50_000, "manual")
    overview = build_overview(session, view="household", start=D(2026, 1, 1), end=D(2026, 2, 28))
    assert overview.kpis.change_vs_previous_month is None


def test_a_zero_balance_in_another_currency_counts_without_an_exchange_rate(session):
    from njord.accounts.service import create_account

    gbp = _account(session, "Home")
    member = create_member(session, "Owner USD")
    inst = create_institution(session, "Bank USD")
    usd = create_account(
        session,
        institution_id=inst.id,
        name="Dollars",
        type="current",
        currency="USD",
        owners={member.id: 10000},
    )
    add_snapshot(session, gbp.id, D(2026, 1, 31), 1_000, "manual")
    add_snapshot(session, usd.id, D(2026, 1, 31), 0, "statement")  # empty, and no USD/GBP rate yet
    overview = build_overview(session, view="household", start=D(2026, 1, 31), end=D(2026, 1, 31))
    assert overview.series[-1].partial is False
    assert overview.series[-1].assets == 1_000
    assert create_account  # imported for clarity


def test_the_series_says_how_much_of_each_point_is_reconstructed_and_which_accounts_are(session):
    a = _account(session, "A")
    b = _account(session, "B")
    add_snapshot(session, a.id, D(2026, 1, 1), 1_000, "manual")
    add_snapshot(session, a.id, D(2026, 1, 31), 1_100, "estimate")
    add_snapshot(session, a.id, D(2026, 2, 28), 1_200, "manual")
    add_snapshot(session, b.id, D(2026, 1, 1), 900, "manual")
    add_snapshot(session, b.id, D(2026, 2, 28), 800, "manual")
    ov = build_overview(session, view="household", start=D(2026, 1, 1), end=D(2026, 2, 28))
    share = {p.date: p.estimated_bp for p in ov.series}
    assert share[D(2026, 1, 1)] == 0
    assert share[D(2026, 1, 31)] == 5_500  # 1,100 of the 2,000 counted that day
    assert share[D(2026, 2, 28)] == 0
    months = {r.name: r.estimated_months for r in ov.accounts}
    assert months == {"A": 1, "B": 0}
