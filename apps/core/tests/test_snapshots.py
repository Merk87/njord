from datetime import date

import pytest
from sqlalchemy import func, select

from njord.accounts.service import (
    AccountError,
    create_account,
    create_institution,
    create_member,
)
from njord.ledger.snapshots import (
    FxConflict,
    NotFound,
    SnapshotConflict,
    add_snapshot,
    balance_as_of,
    delete_fx_rate,
    delete_snapshot,
    fx_rate_as_of,
    set_fx_rate,
)
from njord.models import BalanceSnapshot
from njord.money import RATE_SCALE, parse_rate


@pytest.fixture
def account(session):
    member = create_member(session, "Alex")
    bank = create_institution(session, "Bank")
    acc = create_account(
        session,
        institution_id=bank.id,
        name="Current",
        type="current",
        currency="GBP",
        member_ids=[member.id],
    )
    session.commit()
    return acc


def _count(session):
    return session.scalar(select(func.count()).select_from(BalanceSnapshot))


def test_balance_carries_forward_until_next_snapshot(session, account):
    add_snapshot(session, account.id, date(2026, 1, 31), 100_00, "manual")
    add_snapshot(session, account.id, date(2026, 2, 28), 250_00, "manual")
    assert balance_as_of(session, account.id, date(2026, 1, 15)) is None
    assert balance_as_of(session, account.id, date(2026, 1, 31)).amount_minor == 100_00
    assert balance_as_of(session, account.id, date(2026, 2, 15)).amount_minor == 100_00
    point = balance_as_of(session, account.id, date(2026, 3, 31))
    assert (point.as_of, point.amount_minor, point.currency) == (date(2026, 2, 28), 250_00, "GBP")


def test_snapshot_takes_currency_from_account_and_allows_negative(session, account):
    snap = add_snapshot(session, account.id, date(2026, 1, 31), -50_00, "manual")
    assert snap.currency == "GBP" and snap.amount_minor == -50_00


def test_identical_snapshot_is_idempotent(session, account):
    first = add_snapshot(session, account.id, date(2026, 1, 31), 100_00, "csv")
    again = add_snapshot(session, account.id, date(2026, 1, 31), 100_00, "csv")
    assert first.id == again.id and _count(session) == 1


def test_conflicting_snapshot_raises_and_keeps_original(session, account):
    add_snapshot(session, account.id, date(2026, 1, 31), 100_00, "csv")
    with pytest.raises(SnapshotConflict):
        add_snapshot(session, account.id, date(2026, 1, 31), 999_00, "csv")
    assert balance_as_of(session, account.id, date(2026, 1, 31)).amount_minor == 100_00


def test_another_source_cannot_silently_override_a_value(session, account):
    add_snapshot(session, account.id, date(2026, 1, 31), 100_00, "csv")
    with pytest.raises(SnapshotConflict):
        add_snapshot(session, account.id, date(2026, 1, 31), 120_00, "manual")
    same = add_snapshot(
        session, account.id, date(2026, 1, 31), 100_00, "manual"
    )  # agrees: no new row
    assert same.source == "csv" and _count(session) == 1
    assert balance_as_of(session, account.id, date(2026, 1, 31)).amount_minor == 100_00


def test_deleting_a_snapshot_lets_the_value_be_corrected(session, account):
    wrong = add_snapshot(session, account.id, date(2026, 1, 31), 10_000_00, "manual")
    delete_snapshot(session, wrong.id)
    assert balance_as_of(session, account.id, date(2026, 1, 31)) is None
    with pytest.raises(NotFound):  # checked before re-adding: SQLite reuses the freed id
        delete_snapshot(session, wrong.id)
    add_snapshot(session, account.id, date(2026, 1, 31), 1_000_00, "manual")
    assert balance_as_of(session, account.id, date(2026, 1, 31)).amount_minor == 1_000_00


def test_deleting_an_fx_rate_lets_it_be_corrected(session):
    wrong = set_fx_rate(session, date(2026, 1, 1), "USD", "GBP", parse_rate("8"), "manual")
    delete_fx_rate(session, wrong.id)
    assert fx_rate_as_of(session, "USD", "GBP", date(2026, 1, 5)) is None
    with pytest.raises(NotFound):
        delete_fx_rate(session, wrong.id)
    set_fx_rate(session, date(2026, 1, 1), "USD", "GBP", parse_rate("0.8"), "manual")
    assert fx_rate_as_of(session, "USD", "GBP", date(2026, 1, 5)).rate_scaled == parse_rate("0.8")


def test_unknown_account_raises(session):
    with pytest.raises(AccountError):
        add_snapshot(session, 999, date(2026, 1, 31), 1, "manual")


def test_fx_rate_lookup_is_as_of_and_history_is_stable(session):
    set_fx_rate(session, date(2026, 1, 1), "USD", "GBP", parse_rate("0.80"), "manual")
    before = fx_rate_as_of(session, "USD", "GBP", date(2026, 1, 31))
    set_fx_rate(session, date(2026, 2, 1), "USD", "GBP", parse_rate("0.70"), "manual")
    after = fx_rate_as_of(session, "USD", "GBP", date(2026, 1, 31))
    assert before == after and after.rate_scaled == parse_rate("0.80")
    assert fx_rate_as_of(session, "USD", "GBP", date(2026, 2, 1)).rate_scaled == parse_rate("0.70")
    assert fx_rate_as_of(session, "USD", "GBP", date(2025, 12, 31)) is None


def test_fx_same_currency_is_identity(session):
    point = fx_rate_as_of(session, "GBP", "GBP", date(2026, 1, 1))
    assert point.rate_scaled == RATE_SCALE


def test_fx_inverse_is_used_when_only_the_opposite_pair_exists(session):
    set_fx_rate(session, date(2026, 1, 1), "GBP", "USD", parse_rate("1.25"), "manual")
    point = fx_rate_as_of(session, "USD", "GBP", date(2026, 1, 5))
    assert point.rate_scaled == parse_rate("0.8")


def test_fx_rate_conflict_and_idempotence(session):
    a = set_fx_rate(session, date(2026, 1, 1), "USD", "GBP", parse_rate("0.8"), "manual")
    b = set_fx_rate(session, date(2026, 1, 1), "USD", "GBP", parse_rate("0.8"), "manual")
    assert a.id == b.id
    with pytest.raises(FxConflict):
        set_fx_rate(session, date(2026, 1, 1), "USD", "GBP", parse_rate("0.9"), "manual")
