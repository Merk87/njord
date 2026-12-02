from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import select

from njord.accounts.service import (
    AccountError,
    OwnershipError,
    close_account,
    create_account,
    create_institution,
    create_member,
    equal_shares,
    set_owners,
)
from njord.accounts.types import ACCOUNT_TYPES, effective_liquid
from njord.models import AccountOwner


def _shares(session, account_id):
    rows = session.execute(
        select(AccountOwner.member_id, AccountOwner.share_bp)
        .where(AccountOwner.account_id == account_id)
        .order_by(AccountOwner.member_id)
    ).all()
    return {member: share for member, share in rows}


@pytest.fixture
def household(session):
    alex = create_member(session, "Alex")
    sam = create_member(session, "Sam")
    sage = create_member(session, "Sage")
    bank = create_institution(session, "Bank")
    session.commit()
    return alex, sam, sage, bank


def test_single_owner_gets_all(session, household):
    alex, _, _, bank = household
    acc = create_account(
        session,
        institution_id=bank.id,
        name="Current",
        type="current",
        currency="GBP",
        member_ids=[alex.id],
    )
    assert _shares(session, acc.id) == {alex.id: 10000}


def test_two_owners_default_to_even_split(session, household):
    alex, sam, _, bank = household
    acc = create_account(
        session,
        institution_id=bank.id,
        name="Joint",
        type="current",
        currency="GBP",
        member_ids=[alex.id, sam.id],
    )
    assert _shares(session, acc.id) == {alex.id: 5000, sam.id: 5000}


def test_three_owners_split_sums_to_10000(session, household):
    alex, sam, sage, bank = household
    acc = create_account(
        session,
        institution_id=bank.id,
        name="House",
        type="property",
        currency="GBP",
        member_ids=[alex.id, sam.id, sage.id],
    )
    assert _shares(session, acc.id) == {alex.id: 3334, sam.id: 3333, sage.id: 3333}


@given(st.integers(min_value=1, max_value=12))
def test_equal_shares_always_sum_to_10000(n):
    shares = equal_shares(n)
    assert len(shares) == n and sum(shares) == 10000 and min(shares) >= 1


def test_explicit_owner_shares(session, household):
    alex, sam, _, bank = household
    acc = create_account(
        session,
        institution_id=bank.id,
        name="Flat",
        type="property",
        currency="GBP",
        owners={alex.id: 6000, sam.id: 4000},
    )
    assert _shares(session, acc.id) == {alex.id: 6000, sam.id: 4000}


@pytest.mark.parametrize("owners", [{1: 5000, 2: 4999}, {1: 10001}, {1: 0, 2: 10000}, {}])
def test_bad_shares_are_rejected(session, household, owners):
    alex, sam, _, bank = household
    acc = create_account(
        session,
        institution_id=bank.id,
        name="A",
        type="current",
        currency="GBP",
        member_ids=[alex.id],
    )
    with pytest.raises(OwnershipError):
        set_owners(session, acc.id, owners)
    assert _shares(session, acc.id) == {alex.id: 10000}  # unchanged


def test_unknown_member_is_rejected(session, household):
    alex, _, _, bank = household
    acc = create_account(
        session,
        institution_id=bank.id,
        name="A",
        type="current",
        currency="GBP",
        member_ids=[alex.id],
    )
    with pytest.raises(OwnershipError):
        set_owners(session, acc.id, {999: 10000})


@pytest.mark.parametrize("isa", ["stocks_isa", "cash_isa"])
def test_isa_cannot_be_joint(session, household, isa):
    alex, sam, _, bank = household
    with pytest.raises(OwnershipError):
        create_account(
            session,
            institution_id=bank.id,
            name="ISA",
            type=isa,
            currency="GBP",
            member_ids=[alex.id, sam.id],
        )


def test_unknown_type_and_currency_are_rejected(session, household):
    alex, _, _, bank = household
    with pytest.raises(AccountError):
        create_account(
            session,
            institution_id=bank.id,
            name="X",
            type="nonsense",
            currency="GBP",
            member_ids=[alex.id],
        )
    with pytest.raises(AccountError):
        create_account(
            session,
            institution_id=bank.id,
            name="Y",
            type="current",
            currency="ZZZ",
            member_ids=[alex.id],
        )


def test_account_requires_an_owner(session, household):
    _, _, _, bank = household
    with pytest.raises(OwnershipError):
        create_account(
            session,
            institution_id=bank.id,
            name="Z",
            type="current",
            currency="GBP",
            member_ids=[],
        )


def test_close_account(session, household):
    alex, _, _, bank = household
    acc = create_account(
        session,
        institution_id=bank.id,
        name="Old",
        type="current",
        currency="GBP",
        member_ids=[alex.id],
    )
    close_account(session, acc.id, date(2026, 3, 1))
    assert acc.status == "closed" and acc.closed_on == date(2026, 3, 1)
    with pytest.raises(AccountError):
        close_account(session, 999, date(2026, 3, 1))


def test_type_kinds_and_liquidity_defaults(session, household):
    alex, _, _, bank = household
    assert ACCOUNT_TYPES["credit_card"].kind == "liability"
    assert ACCOUNT_TYPES["current"].kind == "asset"
    acc = create_account(
        session,
        institution_id=bank.id,
        name="Pen",
        type="pension",
        currency="GBP",
        member_ids=[alex.id],
    )
    assert effective_liquid(acc) is False
    acc.liquidity = "liquid"
    assert effective_liquid(acc) is True
    cc = create_account(
        session,
        institution_id=bank.id,
        name="Card",
        type="credit_card",
        currency="GBP",
        member_ids=[alex.id],
    )
    assert effective_liquid(cc) is True
