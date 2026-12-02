from datetime import date

import pytest
from api_helpers import make_account
from sqlalchemy import select

from njord.accounts.service import AccountError
from njord.markets.packages import schedule
from njord.markets.service import SHARE_SCALE
from njord.models import Position

D = date


def total(text):
    from njord.markets.service import parse_shares

    return parse_shares(text)


def test_equal_blocks_split_the_package_and_the_last_takes_the_remainder():
    lots = schedule(total("100"), D(2027, 3, 1), 12, blocks=3)
    assert [d for d, _ in lots] == [D(2027, 3, 1), D(2028, 3, 1), D(2029, 3, 1)]
    assert [n for _, n in lots] == [33_333_333, 33_333_333, 33_333_334]
    assert sum(n for _, n in lots) == 100 * SHARE_SCALE


def test_percentages_give_uneven_blocks_that_still_add_up_exactly():
    lots = schedule(total("1000"), D(2027, 3, 1), 12, percents=["25", "25", "50"])
    assert [n // SHARE_SCALE for _, n in lots] == [250, 250, 500]
    lots = schedule(total("100"), D(2027, 3, 1), 6, percents=["33", "33", "34"])
    assert [n for _, n in lots] == [33_000_000, 33_000_000, 34_000_000]
    assert [d for d, _ in lots] == [D(2027, 3, 1), D(2027, 9, 1), D(2028, 3, 1)]


def test_percentages_must_add_up_to_one_hundred():
    with pytest.raises(AccountError, match="100"):
        schedule(total("100"), D(2027, 3, 1), 12, percents=["33", "33", "33"])


@pytest.mark.parametrize("blocks", [0, -1, 61])
def test_the_number_of_blocks_is_sensible(blocks):
    with pytest.raises(AccountError):
        schedule(total("100"), D(2027, 3, 1), 12, blocks=blocks)


def test_a_vest_on_the_31st_lands_on_the_last_day_of_shorter_months():
    lots = schedule(total("30"), D(2027, 1, 31), 1, blocks=3)
    assert [d for d, _ in lots] == [D(2027, 1, 31), D(2027, 2, 28), D(2027, 3, 31)]


def test_only_a_few_every_values_are_offered():
    with pytest.raises(AccountError):
        schedule(total("100"), D(2027, 3, 1), 5, blocks=3)


def test_a_package_needs_shares():
    with pytest.raises(AccountError):
        schedule(0, D(2027, 3, 1), 12, blocks=3)


BODY = {
    "total": "100",
    "first_vest": "2026-03-01",
    "every_months": 12,
    "blocks": 3,
    "grant_date": "2025-03-01",
    "grant_price": "35",
}


def test_the_preview_says_which_blocks_have_vested_and_saves_nothing(client, app):
    r = client.post("/api/markets/packages/preview?as_of=2026-11-30", json=BODY)
    assert r.status_code == 200, r.text
    lots = r.json()["lots"]
    assert [(lot["on"], lot["shares"], lot["vested"]) for lot in lots] == [
        ("2026-03-01", "33.333333", True),
        ("2027-03-01", "33.333333", False),
        ("2028-03-01", "33.333334", False),
    ]
    from njord.db import session_scope

    with session_scope(app.state.engine) as s:
        assert s.scalars(select(Position)).all() == []


def test_creating_the_package_adds_one_rsu_lot_per_block_with_the_grant_details(client, app):
    acct = make_account(client, "ACME RSUs", "investment", currency="USD")
    r = client.post(
        "/api/markets/packages", json={**BODY, "account_id": acct["id"], "ticker": "acme"}
    )
    assert r.status_code == 201, r.text
    assert r.json()["created"] == 3
    from njord.db import session_scope

    with session_scope(app.state.engine) as s:
        rows = list(s.scalars(select(Position).order_by(Position.as_of)))
        assert [(p.kind, p.ticker, p.as_of, p.shares_micro) for p in rows] == [
            ("rsu", "ACME", D(2026, 3, 1), 33_333_333),
            ("rsu", "ACME", D(2027, 3, 1), 33_333_333),
            ("rsu", "ACME", D(2028, 3, 1), 33_333_334),
        ]
        assert all(
            p.grant_date == D(2025, 3, 1) and p.grant_price_scaled == 35_000_000 for p in rows
        )


def test_a_bad_package_creates_nothing(client, app):
    acct = make_account(client, "ACME RSUs", "investment", currency="USD")
    r = client.post(
        "/api/markets/packages",
        json={**BODY, "account_id": acct["id"], "ticker": "ACME", "grant_price": "cheap"},
    )
    assert r.status_code == 422
    from njord.db import session_scope

    with session_scope(app.state.engine) as s:
        assert s.scalars(select(Position)).all() == []


def test_the_whole_package_is_checked_before_anything_is_saved(client, app):
    acct = make_account(client, "ACME RSUs", "investment", currency="USD")
    r = client.post(
        "/api/markets/packages",
        json={
            **BODY,
            "account_id": acct["id"],
            "ticker": "ACME",
            "blocks": None,
            "percents": ["50", "40"],
        },
    )
    assert r.status_code == 422
    r = client.post("/api/markets/packages", json={**BODY, "account_id": 9999, "ticker": "ACME"})
    assert r.status_code == 422
