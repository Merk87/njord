from datetime import date

import pytest
from sqlalchemy import select

from njord.accounts.service import create_account, create_institution, create_member
from njord.db import make_engine, session_scope
from njord.history.service import BackfillError, backfill
from njord.ledger.snapshots import ESTIMATE_SOURCE, add_snapshot
from njord.models import BalanceSnapshot, BankTransaction, Base, MortgageTerm
from njord.mortgage.service import add_term, configure

D = date


@pytest.fixture
def session(tmp_path):
    engine = make_engine(tmp_path / "h.db")
    Base.metadata.create_all(engine)
    with session_scope(engine) as s:
        yield s


def _account(s, name, type_):
    member = create_member(s, f"Owner {name}")
    inst = create_institution(s, f"Bank {name}")
    return create_account(
        s, institution_id=inst.id, name=name, type=type_, currency="GBP", owners={member.id: 10000}
    )


def _points(s, account):
    rows = s.scalars(
        select(BalanceSnapshot)
        .where(BalanceSnapshot.account_id == account.id)
        .order_by(BalanceSnapshot.as_of)
    )
    return [(r.as_of, r.amount_minor, r.source) for r in rows]


def test_linear_fills_the_month_ends_between_a_given_value_and_the_real_one(session):
    a = _account(session, "Pension", "pension")
    add_snapshot(session, a.id, D(2026, 4, 1), 130_000, "manual")  # the real, later balance
    result = backfill(
        session, a, {"method": "linear", "opening": {"on": "2026-01-01", "amount": "1,000.00"}}
    )
    pts = _points(session, a)
    assert pts[0] == (D(2026, 1, 1), 100_000, "manual")  # what the owner gave is kept as given
    assert [(d, amt) for d, amt, src in pts[1:-1] if src == ESTIMATE_SOURCE] == [
        (D(2026, 1, 31), 110_000),  # 30 of 90 days
        (D(2026, 2, 28), 119_333),
        (D(2026, 3, 31), 129_667),
    ]
    assert pts[-1] == (D(2026, 4, 1), 130_000, "manual")
    assert result.points == 3


def test_running_it_again_replaces_its_estimates_and_never_touches_real_balances(session):
    a = _account(session, "Pension", "pension")
    add_snapshot(session, a.id, D(2026, 4, 1), 130_000, "manual")
    spec = {"method": "linear", "opening": {"on": "2026-01-01", "amount": "1,000.00"}}
    backfill(session, a, spec)
    first = _points(session, a)
    backfill(session, a, spec)
    assert _points(session, a) == first
    backfill(session, a, {**spec, "opening": {"on": "2026-01-01", "amount": "1,000.00"}})
    assert [p for p in _points(session, a) if p[2] != ESTIMATE_SOURCE] == [
        (D(2026, 1, 1), 100_000, "manual"),
        (D(2026, 4, 1), 130_000, "manual"),
    ]


def test_an_opening_that_contradicts_a_real_balance_is_refused(session):
    a = _account(session, "Pension", "pension")
    add_snapshot(session, a.id, D(2026, 1, 1), 5, "manual")
    add_snapshot(session, a.id, D(2026, 4, 1), 130_000, "manual")
    with pytest.raises(BackfillError):
        backfill(
            session, a, {"method": "linear", "opening": {"on": "2026-01-01", "amount": "1.00"}}
        )


def test_there_must_be_a_later_real_balance_to_aim_at(session):
    a = _account(session, "Pension", "pension")
    with pytest.raises(BackfillError, match="later"):
        backfill(
            session, a, {"method": "linear", "opening": {"on": "2026-01-01", "amount": "1.00"}}
        )


def test_opening_an_account_sets_its_opened_date(session):
    a = _account(session, "ISA", "stocks_isa")
    add_snapshot(session, a.id, D(2026, 7, 1), 5_000, "manual")
    backfill(
        session,
        a,
        {
            "method": "linear",
            "opens_account": True,
            "opening": {"on": "2026-04-05", "amount": "0.00"},
        },
    )
    assert a.opened_on == D(2026, 4, 5)


def test_deposits_make_steps_and_the_estimate_ends_where_the_real_balance_is(session):
    a = _account(session, "Cash ISA", "cash_isa")
    add_snapshot(session, a.id, D(2026, 6, 30), 4_020_000, "manual")
    backfill(
        session,
        a,
        {
            "method": "deposits",
            "opening": {"on": "2026-01-01", "amount": "20,000.00"},
            "deposits": [{"on": "2026-04-05", "amount": "20,000.00"}],
        },
    )
    est = {d: amt for d, amt, src in _points(session, a) if src == ESTIMATE_SOURCE}
    assert 2_000_000 < est[D(2026, 3, 31)] < 2_050_000  # before the deposit
    assert 4_000_000 < est[D(2026, 4, 30)] < 4_020_000  # after it
    assert est[D(2026, 5, 31)] > est[D(2026, 4, 30)]


def test_monthly_deposits_are_generated_from_a_start_date(session):
    a = _account(session, "Tidewell", "savings")
    add_snapshot(session, a.id, D(2026, 6, 30), 120_000, "manual")  # 4 deposits of 300 + 0.00
    backfill(
        session,
        a,
        {
            "method": "deposits",
            "opens_account": True,
            "opening": {"on": "2026-03-01", "amount": "0.00"},
            "monthly": {"from": "2026-03-01", "day": 1, "amount": "300.00"},
        },
    )
    est = {d: amt for d, amt, src in _points(session, a) if src == ESTIMATE_SOURCE}
    assert est[D(2026, 3, 31)] == 30_000
    assert est[D(2026, 4, 30)] == 60_000
    assert est[D(2026, 5, 31)] == 90_000


def test_a_mortgage_is_rebuilt_from_what_was_borrowed_and_pinned_to_the_real_balance(session):
    a = _account(session, "Home loan", "mortgage")
    configure(session, a.id, 15, "daily")
    add_term(session, a.id, D(2026, 1, 1), 39_500, 230_000)
    real = 43_000_000
    add_snapshot(session, a.id, D(2026, 6, 30), real, "mortgage_pdf")
    backfill(
        session,
        a,
        {
            "method": "mortgage",
            "opens_account": True,
            "opening": {"on": "2026-01-16", "amount": "440,000.00"},
        },
    )
    pts = _points(session, a)
    assert pts[0] == (D(2026, 1, 16), 44_000_000, "manual")
    est = [amt for _, amt, src in pts if src == ESTIMATE_SOURCE]
    assert est == sorted(est, reverse=True)  # it only goes down
    assert 44_100_000 > est[0] > est[-1] > real  # the first month includes accrued interest


def test_a_card_balance_is_rebuilt_from_its_transactions(session):
    a = _account(session, "Card", "credit_card")
    for posted, amount in [
        (D(2026, 2, 10), -10_000),  # spend 100.00
        (D(2026, 3, 5), -5_000),  # spend 50.00
        (D(2026, 3, 20), 12_000),  # payment of 120.00
        (D(2026, 4, 10), -2_000),  # spend 20.00
    ]:
        session.add(
            BankTransaction(
                account_id=a.id,
                posted_on=posted,
                amount_minor=amount,
                currency="GBP",
                description="x",
                row_key=f"{posted}{amount}",
            )
        )
    session.flush()
    backfill(session, a, {"method": "card", "anchor": {"on": "2026-04-12", "amount": "30.00"}})
    pts = {d: (amt, src) for d, amt, src in _points(session, a)}
    assert pts[D(2026, 4, 12)] == (3_000, "manual")  # the statement balance the owner gave
    assert pts[D(2026, 3, 31)] == (1_000, ESTIMATE_SOURCE)  # before the April spend: 30 - 20
    assert pts[D(2026, 2, 28)] == (8_000, ESTIMATE_SOURCE)  # 30 - 20 + 120 - 50 = 80
    assert D(2026, 1, 31) not in pts  # nothing is known before the first transaction


def test_an_unknown_method_or_a_bad_amount_is_refused(session):
    a = _account(session, "Pension", "pension")
    with pytest.raises(BackfillError):
        backfill(session, a, {"method": "magic"})
    with pytest.raises(BackfillError):
        backfill(session, a, {"method": "linear", "opening": {"on": "2026-01-01", "amount": "abc"}})
    assert MortgageTerm  # imported for the mortgage test


def test_a_card_history_that_would_go_negative_is_refused_because_payments_are_missing(session):
    a = _account(session, "Card", "credit_card")
    for posted, amount in [(D(2026, 2, 5), -100), (D(2026, 3, 10), -500_000)]:
        session.add(
            BankTransaction(
                account_id=a.id,
                posted_on=posted,
                amount_minor=amount,  # 5,000.00 spent in March and never shown as paid
                currency="GBP",
                description="x",
                row_key=f"k{posted}",
            )
        )
    session.flush()
    with pytest.raises(BackfillError, match="payments"):
        backfill(session, a, {"method": "card", "anchor": {"on": "2026-04-12", "amount": "30.00"}})


def test_given_balances_are_stored_as_real_balances(session):
    a = _account(session, "Card", "credit_card")
    result = backfill(
        session,
        a,
        {
            "method": "balances",
            "balances": [
                {"on": "2026-10-12", "amount": "100.00"},
                {"on": "2026-11-12", "amount": "35.00"},
            ],
        },
    )
    assert result.points == 2
    assert _points(session, a) == [
        (D(2026, 10, 12), 10_000, "manual"),
        (D(2026, 11, 12), 3_500, "manual"),
    ]


def test_balances_that_contradict_a_real_one_are_refused(session):
    a = _account(session, "Card", "credit_card")
    add_snapshot(session, a.id, D(2026, 10, 12), 1, "manual")
    with pytest.raises(BackfillError):
        backfill(
            session, a, {"method": "balances", "balances": [{"on": "2026-10-12", "amount": "5.00"}]}
        )


def _tx(session, account, posted, amount, description="x"):
    session.add(
        BankTransaction(
            account_id=account.id,
            posted_on=posted,
            amount_minor=amount,
            currency="GBP",
            description=description,
            row_key=f"{account.id}{posted}{amount}{description}",
        )
    )


def test_a_card_is_rebuilt_with_the_payments_made_from_another_account(session):
    card = _account(session, "Card", "credit_card")
    bank = _account(session, "Current", "current")
    _tx(session, card, D(2026, 2, 5), -10_000)  # spend 100.00
    _tx(session, card, D(2026, 3, 10), -20_000)  # spend 200.00
    _tx(session, bank, D(2026, 3, 20), -15_000, "Bill Payment to Card Holder")  # pays 150.00
    _tx(session, bank, D(2026, 3, 21), -99_900, "Rent")  # not a card payment
    _tx(session, bank, D(2026, 4, 1), 50_000, "Bill Payment to Card Holder")  # money in: ignored
    session.flush()
    backfill(
        session,
        card,
        {
            "method": "card",
            "anchor": {"on": "2026-04-12", "amount": "250.00"},
            "payments": [{"from": "Current", "match": "bill payment to card"}],
        },
    )
    pts = {d: amt for d, amt, src in _points(session, card) if src == ESTIMATE_SOURCE}
    # 31 Mar: owed now 250.00 = owed then + nothing after (no spend or payment after 31 Mar)
    assert pts[D(2026, 3, 31)] == 25_000
    # 28 Feb: undo the March spend (-200.00) and add back the 150.00 payment
    assert pts[D(2026, 2, 28)] == 25_000 - 20_000 + 15_000


def test_a_payment_source_that_does_not_exist_is_an_error(session):
    card = _account(session, "Card", "credit_card")
    with pytest.raises(BackfillError, match="Nowhere"):
        backfill(
            session,
            card,
            {
                "method": "card",
                "anchor": {"on": "2026-04-12", "amount": "1.00"},
                "payments": [{"from": "Nowhere", "match": "x"}],
            },
        )


def test_a_card_is_not_rebuilt_before_its_own_file_begins(session):
    card = _account(session, "Card", "credit_card")
    bank = _account(session, "Current", "current")
    _tx(session, card, D(2026, 3, 10), -20_000)  # the card file starts in March
    _tx(session, bank, D(2026, 1, 15), -500_000, "Bill Payment to Card Holder")  # earlier payment
    session.flush()
    backfill(
        session,
        card,
        {
            "method": "card",
            "anchor": {"on": "2026-04-12", "amount": "250.00"},
            "payments": [{"from": "Current", "match": "bill payment"}],
        },
    )
    dates = [d for d, _, src in _points(session, card) if src == ESTIMATE_SOURCE]
    assert dates == [D(2026, 3, 31)]  # nothing is known about spending before 10 March


def test_real_balances_replace_the_estimates_that_were_there(session):
    a = _account(session, "Card", "credit_card")
    add_snapshot(session, a.id, D(2026, 2, 28), 999, ESTIMATE_SOURCE)
    backfill(
        session,
        a,
        {"method": "balances", "balances": [{"on": "2026-02-12", "amount": "65.00"}]},
    )
    assert _points(session, a) == [(D(2026, 2, 12), 6_500, "manual")]


def test_balances_can_say_the_account_opened_with_the_first_one(session):
    a = _account(session, "ISA", "stocks_isa")
    backfill(
        session,
        a,
        {
            "method": "balances",
            "opens_account": True,
            "balances": [
                {"on": "2026-06-17", "amount": "0.00"},
                {"on": "2026-07-31", "amount": "5.00"},
            ],
        },
    )
    assert a.opened_on == D(2026, 6, 17)
