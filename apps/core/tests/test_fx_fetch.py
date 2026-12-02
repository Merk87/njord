import json
from datetime import date

import pytest
from sqlalchemy import select

from njord.accounts.service import create_account, create_institution, create_member
from njord.db import make_engine, session_scope
from njord.fx.fetch import FxFetchError, parse_series, refresh
from njord.ledger.snapshots import add_snapshot, fx_rate_as_of, set_fx_rate
from njord.models import Base, FxRate
from njord.money import RATE_SCALE

D = date


@pytest.fixture
def session(tmp_path):
    engine = make_engine(tmp_path / "fx.db")
    Base.metadata.create_all(engine)
    with session_scope(engine) as s:
        yield s


def _account(s, name, currency):
    member = create_member(s, f"Owner {name}")
    inst = create_institution(s, f"Bank {name}")
    return create_account(
        s,
        institution_id=inst.id,
        name=name,
        type="current",
        currency=currency,
        owners={member.id: 10000},
    )


def series(rates):
    """What the rate service answers for a range: {date: {quote: rate}} as raw JSON text."""
    return json.dumps(
        {
            "amount": 1.0,
            "base": "USD",
            "start_date": min(rates, default=""),
            "end_date": max(rates, default=""),
            "rates": {d: {"GBP": r} for d, r in rates.items()},
        }
    )


class FakeNet:
    def __init__(self, rates):
        self.rates = rates
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        start, end = url.split("/v1/")[1].split("?")[0].split("..")
        wanted = {d: r for d, r in self.rates.items() if start <= d <= end}
        return series(wanted)


def test_a_series_is_read_into_scaled_integers_without_floats():
    got = parse_series(series({"2026-11-26": 0.7612, "2026-11-27": 0.76211}), "GBP")
    assert got == {D(2026, 11, 26): 76_120_000, D(2026, 11, 27): 76_211_000}
    assert got[D(2026, 11, 27)] * 100_000 // RATE_SCALE == 76_211


@pytest.mark.parametrize("text", ["not json", "{}", json.dumps({"rates": {"2026-11-26": {}}})])
def test_an_answer_that_is_not_a_series_is_refused(text):
    with pytest.raises(FxFetchError):
        parse_series(text, "GBP")


def test_a_foreign_account_gets_a_rate_for_every_day_from_its_first_balance(session):
    usd = _account(session, "Dollars", "USD")
    add_snapshot(session, usd.id, D(2026, 6, 17), 100_000, "manual")
    net = FakeNet({"2026-06-10": 0.74, "2026-06-17": 0.75, "2026-11-27": 0.76})
    result = refresh(session, D(2026, 11, 30), net, "GBP")
    assert result.added == 3 and result.errors == []
    assert "base=USD" in net.urls[0] and "symbols=GBP" in net.urls[0]
    assert "2026-06-10.." in net.urls[0]  # a week before the first balance, for weekends
    assert fx_rate_as_of(session, "USD", "GBP", D(2026, 6, 20)).rate_scaled == 75_000_000
    assert fx_rate_as_of(session, "USD", "GBP", D(2026, 11, 30)).rate_scaled == 76_000_000


def test_running_again_adds_nothing_and_only_asks_for_the_recent_days(session):
    usd = _account(session, "Dollars", "USD")
    add_snapshot(session, usd.id, D(2026, 6, 17), 100_000, "manual")
    net = FakeNet({"2026-06-17": 0.75, "2026-11-27": 0.76})
    refresh(session, D(2026, 11, 30), net, "GBP")
    net.urls.clear()
    net.rates["2026-11-30"] = 0.77
    again = refresh(session, D(2026, 11, 30), net, "GBP")
    assert again.added == 1
    assert "2026-06-17.." not in net.urls[0]
    assert len(session.scalars(select(FxRate)).all()) == 3


def test_a_rate_the_owner_typed_is_never_overwritten(session):
    usd = _account(session, "Dollars", "USD")
    add_snapshot(session, usd.id, D(2026, 11, 20), 100_000, "manual")
    set_fx_rate(session, D(2026, 11, 27), "USD", "GBP", 80_000_000, "manual")
    refresh(session, D(2026, 11, 30), FakeNet({"2026-11-27": 0.76}), "GBP")
    assert fx_rate_as_of(session, "USD", "GBP", D(2026, 11, 27)).rate_scaled == 80_000_000


def test_a_long_history_is_asked_for_in_pieces(session):
    usd = _account(session, "Dollars", "USD")
    add_snapshot(session, usd.id, D(2026, 1, 5), 100_000, "manual")
    net = FakeNet({"2026-01-05": 0.74})
    refresh(session, D(2026, 11, 30), net, "GBP")
    assert len(net.urls) >= 4


def test_no_foreign_account_means_no_request(session):
    _account(session, "Pounds", "GBP")
    net = FakeNet({})
    assert refresh(session, D(2026, 11, 30), net, "GBP").added == 0
    assert net.urls == []


def test_an_unreachable_service_is_reported_and_stores_nothing(session):
    usd = _account(session, "Dollars", "USD")
    add_snapshot(session, usd.id, D(2026, 6, 17), 100_000, "manual")

    def down(url):
        raise FxFetchError("could not reach the rate service")

    result = refresh(session, D(2026, 11, 30), down, "GBP")
    assert result.added == 0 and result.errors == ["USD/GBP: could not reach the rate service"]
    assert session.scalars(select(FxRate)).all() == []


def test_the_server_fetches_rates_on_startup_when_asked_to(tmp_path):
    import time

    from fastapi.testclient import TestClient

    from njord.api.app import create_app
    from njord.config import Settings

    engine = make_engine(tmp_path / "auto.db")
    Base.metadata.create_all(engine)
    with session_scope(engine) as s:
        usd = _account(s, "Dollars", "USD")
        add_snapshot(s, usd.id, date.today(), 100_000, "manual")
    day = date.today().isoformat()
    settings = Settings(
        db_path=tmp_path / "auto.db", allowed_hosts=["testserver"], fx_auto_fetch=True
    )
    app = create_app(settings=settings, engine=engine, fx_get=FakeNet({day: 0.76}))
    with TestClient(app):
        for _ in range(50):
            with session_scope(engine) as s:
                if s.scalars(select(FxRate)).all():
                    break
            time.sleep(0.1)
    with session_scope(engine) as s:
        assert [r.rate_scaled for r in s.scalars(select(FxRate))] == [76_000_000]


def test_the_server_does_not_call_out_unless_asked(tmp_path):
    from fastapi.testclient import TestClient

    from njord.api.app import create_app
    from njord.config import Settings

    engine = make_engine(tmp_path / "off.db")
    Base.metadata.create_all(engine)
    net = FakeNet({})
    app = create_app(
        settings=Settings(db_path=tmp_path / "off.db", allowed_hosts=["testserver"]),
        engine=engine,
        fx_get=net,
    )
    with TestClient(app):
        pass
    assert net.urls == []


def test_a_pound_account_holding_dollar_shares_gets_dollar_rates_from_the_first_lot(session):
    from njord.markets.service import add_position
    from njord.models import SecurityPrice

    pounds = _account(session, "Pound shares", "GBP")
    add_position(session, pounds.id, "ACME", D(2026, 9, 1), "10")
    session.add(
        SecurityPrice(ticker="ACME", as_of=D(2026, 11, 26), close_scaled=42_000_000, currency="USD")
    )
    session.flush()
    net = FakeNet({"2026-08-26": 0.74, "2026-11-27": 0.76})
    result = refresh(session, D(2026, 11, 30), net, "GBP")
    assert result.added == 2 and result.errors == []
    assert "base=USD" in net.urls[0] and "2026-08-25.." in net.urls[0]  # a week before the lot


def test_a_lot_older_than_the_stored_rates_backfills_the_gap_without_refetching_the_rest(session):
    from njord.markets.service import add_position
    from njord.models import SecurityPrice

    pounds = _account(session, "Pound shares", "GBP")
    set_fx_rate(session, D(2026, 6, 10), "USD", "GBP", 74_000_000, "ecb")
    set_fx_rate(session, D(2026, 11, 27), "USD", "GBP", 76_000_000, "ecb")
    add_position(session, pounds.id, "ACME", D(2026, 3, 5), "10")
    session.add(
        SecurityPrice(ticker="ACME", as_of=D(2026, 11, 26), close_scaled=42_000_000, currency="USD")
    )
    session.flush()
    net = FakeNet({"2026-02-26": 0.70, "2026-04-01": 0.71, "2026-11-30": 0.77})
    result = refresh(session, D(2026, 11, 30), net, "GBP")
    assert result.added == 3  # the two early days and the newest one
    starts = [u.split("/v1/")[1].split("..")[0] for u in net.urls]
    assert "2026-02-26" in starts and "2026-11-27" in starts
    assert not any(start in ("2026-06-10", "2026-03-05") for start in starts)


# --- independent review (2026-12-01) -------------------------------------------------------


def test_a_first_balance_on_a_weekend_does_not_make_every_refresh_ask_for_the_gap_again(session):
    usd = _account(session, "Dollars", "USD")
    add_snapshot(session, usd.id, D(2026, 6, 20), 100_000, "manual")  # a Saturday: no rate that day
    net = FakeNet({"2026-06-15": 0.74, "2026-11-27": 0.76})  # the first rate is the Monday after
    refresh(session, D(2026, 11, 30), net, "GBP")
    net.urls.clear()
    refresh(session, D(2026, 11, 30), net, "GBP")
    starts = [u.split("/v1/")[1].split("..")[0] for u in net.urls]
    assert starts == ["2026-11-27"]  # only the recent days, never the weekend before the start


def test_a_write_by_the_owner_while_rates_are_being_fetched_does_not_lose_the_refresh(tmp_path):
    """The background refresh reads, waits for the network, then writes. If the owner saved
    something meanwhile, SQLite refuses that late write at once ("database is locked"): the
    refresh must try again instead of giving up until the next timer."""
    from njord.fx.schedule import run_once

    engine = make_engine(tmp_path / "busy.db")
    Base.metadata.create_all(engine)
    with session_scope(engine) as s:
        usd = _account(s, "Dollars", "USD")
        usd_id = usd.id
        add_snapshot(s, usd_id, D(2026, 6, 17), 100_000, "manual")
    inner = FakeNet({"2026-06-17": 0.75, "2026-11-27": 0.76})
    calls = []

    def get(url):
        if not calls:  # the owner saves a balance while the first request is in flight
            with session_scope(engine) as other:
                add_snapshot(other, usd_id, D(2026, 6, 18), 1, "manual")
        calls.append(url)
        return inner(url)

    result = run_once(engine, "GBP", get, lambda url: (_ for _ in ()).throw(AssertionError(url)))
    assert result.errors == []
    with session_scope(engine) as s:
        assert len(s.scalars(select(FxRate)).all()) == 2


def test_the_scheduled_refresh_follows_the_general_currency_chosen_since_it_started(tmp_path):
    """The server starts its refresh with one currency; a change in Settings must not leave it
    fetching rates into the old one (nor `fetch-fx`, which reads NJORD_REPORTING_CURRENCY)."""
    from njord.fx.schedule import run_once
    from njord.setup import set_reporting_currency

    engine = make_engine(tmp_path / "chosen.db")
    Base.metadata.create_all(engine)
    with session_scope(engine) as s:
        add_snapshot(s, _account(s, "Pounds", "GBP").id, D(2026, 11, 27), 100_000, "manual")
        set_reporting_currency(s, "EUR")
    net = FakeNet({"2026-11-27": 1.15})
    run_once(engine, "GBP", net, lambda url: (_ for _ in ()).throw(AssertionError(url)))
    assert net.urls and all("base=GBP&symbols=EUR" in u for u in net.urls)
