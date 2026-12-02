from datetime import date

import pytest

from njord.mortgage.engine import Overpayment, Term, balance_on, drift, next_payment_date, project

D = date
FLAT = [
    Term(D(2026, 1, 1), 36_500, 100_000)
]  # 3.65% a year = exactly 1000 minor units a day on 10,000,000


def test_next_payment_date_is_strictly_after_the_given_date():
    assert next_payment_date(D(2026, 1, 1), 1) == D(2026, 2, 1)
    assert next_payment_date(D(2026, 1, 15), 1) == D(2026, 2, 1)
    assert next_payment_date(D(2026, 1, 15), 28) == D(2026, 1, 28)
    assert next_payment_date(D(2026, 12, 28), 28) == D(2027, 1, 28)


def test_daily_interest_for_one_period_is_hand_worked():
    terms = [Term(D(2026, 1, 1), 39_500, 50_000)]  # 3.95%
    result = project(D(2026, 1, 1), 10_000_000, 1, terms, [], max_months=1)
    row = result.rows[0]
    # 10,000,000 x 39,500 ppm x 31 days / (365 x 1,000,000) = 33,547.9 -> 33,548
    assert (row.start, row.end, row.opening) == (D(2026, 1, 1), D(2026, 2, 1), 10_000_000)
    assert row.interest == 33_548
    assert row.payment == 50_000
    assert row.principal == 50_000 - 33_548
    assert row.closing == 10_000_000 + 33_548 - 50_000


def test_an_overpayment_reduces_interest_from_its_own_date():
    result = project(
        D(2026, 1, 1), 10_000_000, 1, FLAT, [Overpayment(D(2026, 1, 11), 1_000_000)], max_months=1
    )
    row = result.rows[0]
    assert row.interest == 10 * 1000 + 21 * 900  # 10 days on 10.0m, then 21 days on 9.0m
    assert row.overpayment == 1_000_000
    assert row.closing == 10_000_000 + 28_900 - 100_000 - 1_000_000


def test_a_rate_change_inside_a_period_splits_the_interest():
    terms = [Term(D(2026, 1, 1), 36_500, 100_000), Term(D(2026, 1, 11), 73_000, 100_000)]
    row = project(D(2026, 1, 1), 10_000_000, 1, terms, [], max_months=1).rows[0]
    assert row.interest == 10 * 1000 + 21 * 2000


def test_zero_rate_and_a_final_partial_payment_stop_the_schedule():
    terms = [Term(D(2026, 1, 1), 0, 100_000)]
    result = project(D(2026, 1, 1), 150_000, 1, terms, [])
    assert [r.payment for r in result.rows] == [100_000, 50_000]
    assert result.rows[-1].closing == 0
    assert result.repaid_on == D(2026, 3, 1)
    assert result.never_repaid is False
    assert result.total_interest == 0


def test_a_payment_that_does_not_cover_the_interest_is_flagged():
    terms = [Term(D(2026, 1, 1), 100_000, 1_000)]  # 10% on 10m is far above 10.00 a month
    result = project(D(2026, 1, 1), 10_000_000, 1, terms, [], max_months=24)
    assert result.never_repaid is True
    assert result.repaid_on is None
    assert len(result.rows) == 24
    assert any("does not cover the interest" in w for w in result.warnings)
    assert result.rows[-1].closing > 10_000_000


def test_an_overpayment_larger_than_the_balance_is_capped():
    terms = [Term(D(2026, 1, 1), 0, 10_000)]
    result = project(D(2026, 1, 1), 50_000, 1, terms, [Overpayment(D(2026, 1, 10), 9_000_000)])
    assert result.rows[0].overpayment == 50_000
    assert result.rows[0].closing == 0


def test_overpayments_on_or_before_the_anchor_are_ignored_because_the_balance_includes_them():
    result = project(
        D(2026, 1, 1), 10_000_000, 1, FLAT, [Overpayment(D(2026, 1, 1), 500_000)], max_months=1
    )
    assert result.rows[0].overpayment == 0


def test_monthly_basis_uses_one_twelfth_of_the_rate():
    result = project(
        D(2026, 1, 1),
        12_000_000,
        1,
        [Term(D(2026, 1, 1), 60_000, 0)],
        [],
        basis="monthly",
        max_months=1,
    )
    assert result.rows[0].interest == 60_000  # 12,000,000 x 6% / 12


def test_a_missing_term_is_an_error():
    with pytest.raises(ValueError, match="no interest rate"):
        project(D(2026, 1, 1), 10, 1, [], [])


def test_balance_on_a_date_inside_a_period_accrues_interest_without_a_payment():
    assert balance_on(D(2026, 1, 1), 10_000_000, 1, FLAT, [], D(2026, 1, 16)) == 10_015_000
    assert (
        balance_on(D(2026, 1, 1), 10_000_000, 1, FLAT, [], D(2026, 2, 1))
        == 10_000_000 + 31_000 - 100_000
    )
    assert balance_on(D(2026, 1, 1), 10_000_000, 1, FLAT, [], D(2026, 1, 1)) == 10_000_000


def test_drift_compares_the_projection_with_the_entered_balance():
    points = [(D(2026, 1, 1), 10_000_000), (D(2026, 2, 1), 9_900_000), (D(2026, 3, 1), 9_800_000)]
    rows = drift(points, 1, FLAT, [])
    assert [(r.from_date, r.to_date) for r in rows] == [
        (D(2026, 1, 1), D(2026, 2, 1)),
        (D(2026, 2, 1), D(2026, 3, 1)),
    ]
    assert rows[0].expected == 9_931_000
    assert rows[0].actual == 9_900_000
    assert rows[0].difference == -31_000


def test_monthly_basis_accrues_a_part_month_pro_rata_not_a_whole_month():
    terms = [Term(D(2026, 1, 1), 60_000, 0)]  # 6% a year, monthly basis: 60,000 for the full month
    bal = balance_on(D(2026, 1, 1), 12_000_000, 1, terms, [], D(2026, 1, 16), basis="monthly")
    assert bal == 12_000_000 + 29_032  # 60,000 x 15 / 31 days
    assert (
        balance_on(D(2026, 1, 1), 12_000_000, 1, terms, [], D(2026, 2, 1), basis="monthly")
        == 12_060_000
    )


def test_a_runaway_balance_stops_before_exceeding_the_safe_integer_range():
    from njord.money import MAX_MINOR

    terms = [Term(D(2026, 1, 1), 1_000_000, 0)]  # 100% a year, nothing paid
    result = project(D(2026, 1, 1), 10_000_000, 1, terms, [])
    assert result.never_repaid is True
    assert all(r.closing <= MAX_MINOR for r in result.rows)
    assert any("grows beyond" in w for w in result.warnings)


# ---- interest capitalised at month end (Lloyds-style) ---------------------------------------
# 36.5% a year is exactly 0.1% a day, so every figure below can be checked by hand.

DAILY_01 = [Term(date(2026, 1, 1), 365_000, 100_000)]  # 1,000.00 a month


def _month_end(**kw):
    args = dict(
        anchor_date=date(2026, 1, 31),
        anchor_balance=10_000_000,
        payment_day=8,
        terms=DAILY_01,
        overpayments=[],
        basis="month_end",
    )
    args.update(kw)
    return project(**args)


def test_month_end_interest_accrues_daily_and_is_charged_on_the_last_day():
    feb = _month_end(max_months=1).rows[0]
    # 8 days on 100,000.00 = 800.00, then 20 days on 99,000.00 = 1,980.00
    assert (feb.start, feb.end) == (date(2026, 1, 31), date(2026, 2, 28))
    assert (feb.opening, feb.interest, feb.payment) == (10_000_000, 278_000, 100_000)
    assert feb.closing == 10_178_000  # 99,000.00 + 2,780.00


def test_month_end_overpayment_reduces_the_balance_from_its_date():
    over = [Overpayment(date(2026, 2, 15), 1_000_000)]
    feb = _month_end(overpayments=over, max_months=1).rows[0]
    # 800.00 + 7 days on 99,000.00 (693.00) + 13 days on 89,000.00 (1,157.00)
    assert (feb.interest, feb.overpayment, feb.closing) == (265_000, 1_000_000, 9_165_000)


def test_an_anchor_in_the_middle_of_the_month_gets_the_whole_months_interest():
    # 99,000.00 owed on 20 Feb, after the payment on the 8th: same month as above
    feb = _month_end(anchor_date=date(2026, 2, 20), anchor_balance=9_900_000, max_months=1).rows[0]
    assert (feb.start, feb.end) == (date(2026, 2, 20), date(2026, 2, 28))
    assert (feb.interest, feb.payment, feb.closing) == (278_000, 0, 10_178_000)


def test_month_end_balance_hides_interest_not_yet_charged():
    args = (date(2026, 1, 31), 10_000_000, 8, DAILY_01, [])
    assert balance_on(*args, date(2026, 2, 7), "month_end") == 10_000_000
    assert balance_on(*args, date(2026, 2, 20), "month_end") == 9_900_000  # paid on the 8th
    assert balance_on(*args, date(2026, 2, 28), "month_end") == 10_178_000  # charged today


def test_drift_is_zero_when_balances_follow_the_month_end_convention():
    points = [
        (date(2026, 1, 31), 10_000_000),
        (date(2026, 2, 20), 9_900_000),
        (date(2026, 2, 28), 10_178_000),
    ]
    assert [d.difference for d in drift(points, 8, DAILY_01, [], "month_end")] == [0, 0]


def test_a_final_payment_clears_the_balance_and_the_few_pence_of_tail():
    p = _month_end(anchor_balance=50_000)
    assert p.never_repaid is False and p.repaid_on is not None and p.repaid_on <= date(2026, 4, 30)
    assert p.rows[-1].closing == 0


def test_month_end_does_not_warn_about_the_payment_already_made_before_the_anchor():
    # anchored on the 15th, after the payment on the 10th: the first part month carries no payment
    # but a normal payment (1,000.00 against about 310.00 of interest) covers the interest
    p = _month_end(
        anchor_date=date(2026, 1, 15),
        anchor_balance=9_900_000,
        payment_day=10,
        terms=FLAT,
        max_months=3,
    )
    assert all("does not cover" not in w for w in p.warnings)
    assert p.rows[0].payment == 0 and p.rows[1].payment == 100_000


def test_month_end_still_warns_when_a_full_month_payment_really_is_too_small():
    low = [Term(date(2026, 1, 1), 365_000, 1_000)]  # 10.00 a month against ~3,000 of interest
    p = _month_end(terms=low, max_months=4)
    assert any("does not cover" in w for w in p.warnings)
