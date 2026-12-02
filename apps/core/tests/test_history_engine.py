from datetime import date

import pytest

from njord.history.engine import (
    interpolate_deposits,
    interpolate_linear,
    month_ends_between,
    monthly_deposits,
)

D = date


def test_month_ends_strictly_between_two_dates():
    assert month_ends_between(D(2026, 1, 16), D(2026, 4, 30)) == [
        D(2026, 1, 31),
        D(2026, 2, 28),
        D(2026, 3, 31),
    ]  # the end date itself is a real balance, so it is not repeated
    assert month_ends_between(D(2026, 1, 31), D(2026, 3, 1)) == [D(2026, 2, 28)]
    assert month_ends_between(D(2026, 5, 1), D(2026, 5, 20)) == []


def test_linear_interpolation_is_exact_at_the_ends_and_proportional_between():
    pts = interpolate_linear(D(2026, 1, 1), 100_000, D(2026, 1, 31), 130_000, [D(2026, 1, 16)])
    assert pts == [(D(2026, 1, 16), 115_000)]  # 15 of 30 days


def test_linear_works_downwards_and_rounds_half_even():
    pts = interpolate_linear(D(2026, 1, 1), 1_000, D(2026, 1, 4), 0, [D(2026, 1, 2), D(2026, 1, 3)])
    assert pts == [(D(2026, 1, 2), 667), (D(2026, 1, 3), 333)]


def test_linear_refuses_an_end_that_is_not_after_the_start():
    with pytest.raises(ValueError):
        interpolate_linear(D(2026, 1, 5), 1, D(2026, 1, 5), 2, [])


def test_monthly_deposits_follow_the_day_and_clamp_short_months():
    got = monthly_deposits(D(2026, 1, 31), 31, 30_000, D(2026, 4, 30))
    assert got == [
        (D(2026, 1, 31), 30_000),
        (D(2026, 2, 28), 30_000),
        (D(2026, 3, 31), 30_000),
        (D(2026, 4, 30), 30_000),
    ]
    assert monthly_deposits(D(2026, 2, 21), 21, 30_000, D(2026, 2, 20)) == []


def test_a_block_deposit_makes_a_step_and_the_interest_is_spread_by_balance_days():
    # 20,000.00 opening, +20,000.00 on 1 Mar, ends at 40,300.00 on 1 May: 300.00 of interest.
    deposits = [(D(2026, 3, 1), 2_000_000)]
    pts = interpolate_deposits(
        D(2026, 1, 1),
        2_000_000,
        deposits,
        D(2026, 5, 1),
        4_030_000,
        [D(2026, 2, 28), D(2026, 3, 31)],
    )
    feb, mar = dict(pts)[D(2026, 2, 28)], dict(pts)[D(2026, 3, 31)]
    assert 2_000_000 < feb < 2_000_000 + 15_000  # no step yet, only a little interest
    assert mar > 4_000_000  # the deposit is in
    assert mar < 4_030_000


def test_the_last_point_lands_on_the_real_balance_when_interest_is_all_accounted_for():
    # Tidewell-style: opens at 0, 300.00 on the 1st of each month, ends at a real 3,100.00
    deposits = monthly_deposits(D(2026, 2, 1), 1, 30_000, D(2026, 11, 30))
    end = D(2026, 11, 30)
    pts = interpolate_deposits(D(2026, 2, 1), 0, deposits, end, 310_000, [D(2026, 10, 31)])
    oct31 = dict(pts)[D(2026, 10, 31)]
    assert 2_700_000 // 10 < oct31 < 310_000  # 9 deposits plus most of the interest
    assert oct31 >= 9 * 30_000


def test_no_money_at_all_means_no_interest_to_spread():
    pts = interpolate_deposits(D(2026, 1, 1), 0, [], D(2026, 3, 1), 0, [D(2026, 2, 1)])
    assert pts == [(D(2026, 2, 1), 0)]


def test_interest_that_cannot_be_spread_is_an_error():
    with pytest.raises(ValueError, match="interest"):
        interpolate_deposits(D(2026, 1, 1), 0, [], D(2026, 3, 1), 500, [D(2026, 2, 1)])
