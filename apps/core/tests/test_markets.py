import json
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from njord.accounts.service import AccountError, create_account, create_institution, create_member
from njord.db import make_engine, session_scope
from njord.ledger.snapshots import (
    ESTIMATE_SOURCE,
    MARKET_SOURCE,
    SnapshotConflict,
    add_snapshot,
    set_fx_rate,
)
from njord.markets.prices import MarketError, parse_chart
from njord.markets.service import add_position, parse_shares, refresh
from njord.models import BalanceSnapshot, Base, SecurityPrice

D = date


@pytest.fixture
def session(tmp_path):
    engine = make_engine(tmp_path / "m.db")
    Base.metadata.create_all(engine)
    with session_scope(engine) as s:
        yield s


def _account(s, name="Match shares", currency="USD", type_="investment"):
    member = create_member(s, f"Owner {name}")
    inst = create_institution(s, f"Broker {name}")
    return create_account(
        s,
        institution_id=inst.id,
        name=name,
        type=type_,
        currency=currency,
        owners={member.id: 10000},
    )


def stamp(y, m, d):
    return int(datetime(y, m, d, 14, 30, tzinfo=UTC).timestamp())


def chart(closes, currency="USD"):
    """What the price service answers: {date: close text}. Closes stay text so no float is made."""
    days = sorted(closes)
    body = {
        "chart": {
            "result": [
                {
                    "meta": {"currency": currency, "symbol": "ACME", "gmtoffset": -18000},
                    "timestamp": [stamp(*day) for day in days],
                    "indicators": {"quote": [{"close": [closes[day] for day in days]}]},
                }
            ],
            "error": None,
        }
    }
    return json.dumps(body)


class FakeNet:
    def __init__(self, closes, currency="USD"):
        self.closes, self.currency, self.urls = closes, currency, []

    def __call__(self, url):
        self.urls.append(url)
        return chart(self.closes, self.currency)


def test_a_chart_is_read_into_scaled_integers_and_float_noise_is_rounded_to_four_decimals():
    currency, prices = parse_chart(
        chart({(2026, 11, 26): 55.349998474121094, (2026, 11, 27): 42.12})
    )
    assert currency == "USD"
    assert prices == {D(2026, 11, 26): 55_350_000, D(2026, 11, 27): 42_120_000}


def test_days_with_no_close_are_skipped():
    text = chart({(2026, 11, 26): 40.0, (2026, 11, 27): None})
    assert parse_chart(text)[1] == {D(2026, 11, 26): 40_000_000}


@pytest.mark.parametrize("text", ["not json", "{}", json.dumps({"chart": {"result": None}})])
def test_an_answer_that_is_not_a_chart_is_refused(text):
    with pytest.raises(MarketError):
        parse_chart(text)


@pytest.mark.parametrize(
    ("text", "micro"),
    [("12", 12_000_000), ("12.5", 12_500_000), ("0.000001", 1), ("1,200.25", 1_200_250_000)],
)
def test_shares_are_whole_or_fractional_without_floats(text, micro):
    assert parse_shares(text) == micro


@pytest.mark.parametrize("text", ["", "-1", "abc", "1.0000001", "1e3"])
def test_a_bad_share_count_is_refused(text):
    with pytest.raises(AccountError):
        parse_shares(text)


def test_prices_become_the_value_of_the_holding_at_each_month_end_and_the_latest_day(session):
    a = _account(session)
    add_position(session, a.id, "acme", D(2026, 9, 1), "10")
    net = FakeNet(
        {
            (2026, 9, 29): 30.0,
            (2026, 9, 30): 31.0,
            (2026, 10, 15): 35.0,
            (2026, 10, 30): 40.0,
            (2026, 11, 26): 42.12,
        }
    )
    result = refresh(session, D(2026, 11, 30), net)
    assert result.errors == [] and result.prices == 5
    snaps = {
        s.as_of: (s.amount_minor, s.source)
        for s in session.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id == a.id))
    }
    assert snaps == {
        D(2026, 9, 30): (31_000, MARKET_SOURCE),
        D(2026, 10, 30): (40_000, MARKET_SOURCE),
        D(2026, 11, 26): (42_120, MARKET_SOURCE),
    }
    assert "ACME" in net.urls[0] and "2026-08" not in net.urls[0]


def test_the_number_of_shares_in_force_on_each_day_is_used(session):
    a = _account(session)
    add_position(session, a.id, "ACME", D(2026, 9, 1), "10")
    add_position(session, a.id, "ACME", D(2026, 10, 10), "15.5")  # bought more
    refresh(session, D(2026, 11, 30), FakeNet({(2026, 9, 30): 10.0, (2026, 10, 30): 10.0}))
    got = {
        s.as_of: s.amount_minor
        for s in session.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id == a.id))
    }
    assert got == {D(2026, 9, 30): 10_000, D(2026, 10, 30): 25_500}


def test_running_again_updates_the_latest_price_and_adds_nothing_else(session):
    a = _account(session)
    add_position(session, a.id, "ACME", D(2026, 9, 1), "10")
    refresh(session, D(2026, 11, 30), FakeNet({(2026, 11, 26): 42.0}))
    refresh(session, D(2026, 11, 30), FakeNet({(2026, 11, 26): 43.0}))  # close was revised
    snaps = session.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id == a.id)).all()
    assert [s.amount_minor for s in snaps] == [43_000]
    assert len(session.scalars(select(SecurityPrice)).all()) == 1


def test_a_balance_the_owner_typed_is_never_overwritten_by_a_market_value(session):
    a = _account(session)
    add_snapshot(session, a.id, D(2026, 11, 26), 99_999, "manual")
    add_position(session, a.id, "ACME", D(2026, 9, 1), "10")
    refresh(session, D(2026, 11, 30), FakeNet({(2026, 11, 26): 42.0}))
    snaps = session.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id == a.id)).all()
    assert [(s.amount_minor, s.source) for s in snaps] == [(99_999, "manual")]


def test_a_market_value_replaces_an_estimate_but_not_the_other_way_round(session):
    a = _account(session)
    add_snapshot(session, a.id, D(2026, 11, 26), 1, ESTIMATE_SOURCE)
    add_position(session, a.id, "ACME", D(2026, 9, 1), "10")
    refresh(session, D(2026, 11, 30), FakeNet({(2026, 11, 26): 42.0}))
    add_snapshot(session, a.id, D(2026, 11, 26), 5, ESTIMATE_SOURCE)
    snaps = session.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id == a.id)).all()
    assert [(s.amount_minor, s.source) for s in snaps] == [(42_000, MARKET_SOURCE)]


def test_a_real_balance_after_a_market_value_replaces_it(session):
    a = _account(session)
    add_position(session, a.id, "ACME", D(2026, 9, 1), "10")
    refresh(session, D(2026, 11, 30), FakeNet({(2026, 11, 26): 42.0}))
    add_snapshot(session, a.id, D(2026, 11, 26), 50_000, "manual")
    snaps = session.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id == a.id)).all()
    assert [(s.amount_minor, s.source) for s in snaps] == [(50_000, "manual")]
    with pytest.raises(SnapshotConflict):
        add_snapshot(session, a.id, D(2026, 11, 26), 1, "manual")


def test_a_stock_quoted_in_another_currency_than_its_account_is_reported_not_valued(session):
    a = _account(session, currency="GBP")
    add_position(session, a.id, "ACME", D(2026, 9, 1), "10")
    result = refresh(session, D(2026, 11, 30), FakeNet({(2026, 11, 26): 42.0}, currency="USD"))
    assert any("USD" in e and "GBP" in e for e in result.errors)
    assert session.scalars(select(BalanceSnapshot)).all() == []


def test_no_holdings_means_no_request(session):
    _account(session)
    net = FakeNet({})
    assert refresh(session, D(2026, 11, 30), net).prices == 0
    assert net.urls == []


def test_an_unreachable_price_service_is_reported(session):
    a = _account(session)
    add_position(session, a.id, "ACME", D(2026, 9, 1), "10")

    def down(url):
        raise MarketError("could not reach the price service")

    result = refresh(session, D(2026, 11, 30), down)
    assert result.errors == ["ACME: could not reach the price service"]


def test_a_ticker_must_look_like_one_and_the_account_must_exist(session):
    a = _account(session)
    with pytest.raises(AccountError):
        add_position(session, a.id, "not a ticker!", D(2026, 9, 1), "1")
    with pytest.raises(AccountError):
        add_position(session, 9999, "ACME", D(2026, 9, 1), "1")


def test_open_market_shares_and_rsus_are_two_lines_that_add_up_in_the_account(session):
    a = _account(session)
    add_position(session, a.id, "ACME", D(2026, 9, 1), "10")
    add_position(session, a.id, "ACME", D(2026, 9, 1), "5", kind="rsu")  # same day, other kind
    refresh(session, D(2026, 11, 30), FakeNet({(2026, 9, 30): 10.0}))
    snaps = session.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id == a.id)).all()
    assert [s.amount_minor for s in snaps] == [15_000]


def test_two_lots_on_the_same_day_add_up(session):
    a = _account(session)
    add_position(session, a.id, "ACME", D(2026, 9, 1), "10")
    add_position(session, a.id, "ACME", D(2026, 9, 1), "2.5")
    refresh(session, D(2026, 11, 30), FakeNet({(2026, 9, 30): 10.0}))
    snaps = session.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id == a.id)).all()
    assert [s.amount_minor for s in snaps] == [12_500]


def test_selling_takes_shares_away_and_cannot_take_more_than_are_held(session):
    a = _account(session)
    add_position(session, a.id, "ACME", D(2026, 9, 1), "10")
    add_position(session, a.id, "ACME", D(2026, 10, 1), "4", side="sell")
    refresh(session, D(2026, 11, 30), FakeNet({(2026, 9, 30): 10.0, (2026, 10, 30): 10.0}))
    got = {
        s.as_of: s.amount_minor
        for s in session.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id == a.id))
    }
    assert got == {D(2026, 9, 30): 10_000, D(2026, 10, 30): 6_000}
    with pytest.raises(AccountError, match="more shares than"):
        add_position(session, a.id, "ACME", D(2026, 10, 15), "7", side="sell")
    with pytest.raises(AccountError, match="more shares than"):
        add_position(session, a.id, "ACME", D(2026, 8, 1), "1", side="sell")  # nothing yet then


def test_selling_an_open_market_lot_never_touches_the_rsu_shares(session):
    a = _account(session)
    add_position(session, a.id, "ACME", D(2026, 9, 1), "10", kind="rsu")
    with pytest.raises(AccountError, match="more shares than"):
        add_position(session, a.id, "ACME", D(2026, 10, 1), "1", side="sell")


def test_a_line_dated_in_the_future_is_not_worth_anything_yet(session):
    a = _account(session)
    add_position(session, a.id, "ACME", D(2027, 3, 1), "30", kind="rsu")
    refresh(session, D(2026, 11, 30), FakeNet({(2026, 11, 26): 42.0}))
    assert session.scalars(select(BalanceSnapshot)).all() == []


def test_a_kind_must_be_open_market_or_rsu(session):
    a = _account(session)
    with pytest.raises(AccountError):
        add_position(session, a.id, "ACME", D(2026, 9, 1), "10", kind="gift")


def test_shares_quoted_in_dollars_in_a_pound_account_are_converted_at_each_days_rate(session):
    a = _account(session, currency="GBP")
    add_position(session, a.id, "ACME", D(2026, 9, 1), "10")
    set_fx_rate(session, D(2026, 9, 1), "USD", "GBP", 75_000_000, "ecb")
    set_fx_rate(session, D(2026, 10, 15), "USD", "GBP", 80_000_000, "ecb")
    result = refresh(session, D(2026, 11, 30), FakeNet({(2026, 9, 30): 40.0, (2026, 10, 30): 40.0}))
    assert result.errors == []
    got = {
        s.as_of: s.amount_minor
        for s in session.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id == a.id))
    }
    assert got == {D(2026, 9, 30): 30_000, D(2026, 10, 30): 32_000}  # 400 USD x 0.75, then x 0.80


def test_without_a_rate_for_the_day_the_value_is_not_made_up(session):
    a = _account(session, currency="GBP")
    add_position(session, a.id, "ACME", D(2026, 9, 1), "10")
    result = refresh(session, D(2026, 11, 30), FakeNet({(2026, 9, 30): 40.0}))
    assert any("USD/GBP" in e and "rate" in e for e in result.errors)
    assert session.scalars(select(BalanceSnapshot)).all() == []


def test_a_lot_keeps_the_price_paid_and_may_leave_it_out(session):
    a = _account(session)
    lot = add_position(session, a.id, "ACME", D(2026, 9, 1), "10", price="30.25")
    blank = add_position(session, a.id, "ACME", D(2026, 9, 2), "5")
    assert lot.price_scaled == 30_250_000 and blank.price_scaled is None
    with pytest.raises(AccountError):
        add_position(session, a.id, "ACME", D(2026, 9, 3), "1", price="cheap")
    with pytest.raises(AccountError):
        add_position(session, a.id, "ACME", D(2026, 9, 3), "1", price="-1")


def test_an_rsu_lot_keeps_the_grant_date_and_the_price_at_grant(session):
    a = _account(session)
    lot = add_position(
        session,
        a.id,
        "ACME",
        D(2027, 3, 1),
        "30",
        kind="rsu",
        grant_date=D(2026, 3, 1),
        grant_price="35.5",
    )
    assert (lot.grant_date, lot.grant_price_scaled) == (D(2026, 3, 1), 35_500_000)


def test_grant_details_belong_to_rsus_only(session):
    a = _account(session)
    with pytest.raises(AccountError, match="RSU"):
        add_position(session, a.id, "ACME", D(2026, 9, 1), "10", grant_price="30")
    with pytest.raises(AccountError, match="RSU"):
        add_position(session, a.id, "ACME", D(2026, 9, 1), "10", grant_date=D(2026, 1, 1))


def test_a_grant_cannot_be_dated_after_its_vest(session):
    a = _account(session)
    with pytest.raises(AccountError, match="grant"):
        add_position(
            session, a.id, "ACME", D(2026, 9, 1), "10", kind="rsu", grant_date=D(2026, 10, 1)
        )


def test_prices_are_fetched_even_when_every_lot_is_still_in_the_future(session):
    a = _account(session)
    add_position(session, a.id, "ACME", D(2027, 3, 1), "30", kind="rsu")
    net = FakeNet({(2026, 11, 26): 42.12})
    result = refresh(session, D(2026, 11, 30), net)
    assert result.prices == 1 and result.errors == []


def test_market_values_that_no_longer_apply_are_removed_when_the_lot_is_deleted_or_moved(session):
    from njord.markets.service import delete_position, revalue_all

    a = _account(session)
    old = add_position(session, a.id, "ACME", D(2026, 3, 5), "10", kind="rsu")
    refresh(session, D(2026, 11, 30), FakeNet({(2026, 3, 31): 40.0, (2026, 11, 26): 42.0}))
    assert session.scalars(select(BalanceSnapshot)).all() != []
    # the owner moves the vest to next year: delete the lot and add it again later
    delete_position(session, old.id)
    add_position(session, a.id, "ACME", D(2027, 3, 16), "10", kind="rsu")
    assert revalue_all(session, D(2026, 11, 30)) == []
    assert session.scalars(select(BalanceSnapshot)).all() == []  # nothing has vested: nothing owned


def test_deleting_the_last_lot_clears_the_values_it_made(session):
    from njord.markets.service import delete_position, revalue_all

    a = _account(session)
    lot = add_position(session, a.id, "ACME", D(2026, 9, 1), "10")
    refresh(session, D(2026, 11, 30), FakeNet({(2026, 9, 30): 10.0}))
    delete_position(session, lot.id)
    revalue_all(session, D(2026, 11, 30))
    assert session.scalars(select(BalanceSnapshot)).all() == []


def test_a_balance_the_owner_typed_survives_the_clean_up(session):
    from njord.markets.service import delete_position, revalue_all

    a = _account(session)
    lot = add_position(session, a.id, "ACME", D(2026, 9, 1), "10")
    add_snapshot(session, a.id, D(2026, 10, 31), 5_000, "manual")
    refresh(session, D(2026, 11, 30), FakeNet({(2026, 9, 30): 10.0, (2026, 10, 30): 10.0}))
    delete_position(session, lot.id)
    revalue_all(session, D(2026, 11, 30))
    snaps = session.scalars(select(BalanceSnapshot)).all()
    assert [(s.as_of, s.source) for s in snaps] == [(D(2026, 10, 31), "manual")]


# --- independent review (2026-12-01) -------------------------------------------------------


def test_a_price_quoted_in_pence_is_read_as_pounds():
    # London listings are quoted in pence ("GBp"): 1234.5 pence is 12.345 pounds, not 1234.5.
    currency, prices = parse_chart(chart({(2026, 11, 26): 1234.5}, currency="GBp"))
    assert currency == "GBP"
    assert prices == {D(2026, 11, 26): 12_345_000}


def test_a_gbx_quote_is_also_pence():
    currency, prices = parse_chart(chart({(2026, 11, 26): 250.0}, currency="GBX"))
    assert (currency, prices) == ("GBP", {D(2026, 11, 26): 2_500_000})


def test_a_quote_in_a_currency_the_app_does_not_know_is_reported_not_crashed(session):
    a = _account(session, currency="GBP")
    add_position(session, a.id, "ACME", D(2026, 9, 1), "10")
    result = refresh(session, D(2026, 11, 30), FakeNet({(2026, 11, 26): 42.0}, currency="ZAc"))
    assert any("ZAC" in e.upper() for e in result.errors)
    assert session.scalars(select(SecurityPrice)).all() == []


def test_a_lot_older_than_the_stored_prices_fetches_the_earlier_prices_too(session):
    a = _account(session)
    add_position(session, a.id, "ACME", D(2026, 9, 1), "10")
    net = FakeNet({(2026, 8, 28): 20.0, (2026, 9, 30): 31.0, (2026, 11, 26): 42.0})
    refresh(session, D(2026, 11, 30), net)
    add_position(session, a.id, "ACME", D(2026, 3, 2), "5")  # an older purchase, added later
    net = FakeNet({(2026, 3, 2): 10.0, (2026, 3, 31): 12.0, (2026, 8, 28): 20.0})
    refresh(session, D(2026, 11, 30), net)
    starts = [u.split("period1=")[1].split("&")[0] for u in net.urls]
    earliest = datetime(2026, 2, 23, tzinfo=UTC).timestamp()
    assert any(int(start) <= earliest for start in starts)
    days = {p.as_of for p in session.scalars(select(SecurityPrice))}
    assert D(2026, 3, 31) in days


def test_a_stable_ticker_is_not_asked_for_its_early_days_again(session):
    a = _account(session)
    add_position(session, a.id, "ACME", D(2026, 9, 6), "10")  # a Sunday
    net = FakeNet({(2026, 9, 1): 20.0, (2026, 11, 26): 42.0})  # first close the week before
    refresh(session, D(2026, 11, 30), net)
    net.urls.clear()
    refresh(session, D(2026, 11, 30), net)
    assert len(net.urls) == 1


@pytest.mark.parametrize("text", ["1000000001", "99999999999999999999"])
def test_an_absurd_number_of_shares_is_refused_not_stored(text):
    with pytest.raises(AccountError):
        parse_shares(text)


def test_an_absurd_price_is_refused(session):
    a = _account(session)
    with pytest.raises(AccountError):
        add_position(session, a.id, "ACME", D(2026, 9, 1), "1", price="99999999999999999999")
