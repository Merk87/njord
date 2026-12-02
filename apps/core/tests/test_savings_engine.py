from datetime import date

import pytest

from njord.savings.engine import (
    SCALE,
    RateTerm,
    accrue,
    forecast_rates,
    period_rate,
    simulate_rates,
    term_at,
)

D = date
FOUR = 40_000  # 4.00% AER in parts per million


def test_twelve_monthly_steps_compound_to_exactly_the_aer():
    x = period_rate(FOUR, 12)
    assert (SCALE + x) ** 12 <= SCALE**11 * (SCALE + FOUR * 10**6) < (SCALE + x + 1) ** 12
    assert 3_273_000_000 < x < 3_274_000_000  # 1.04 ** (1/12) - 1 = 0.3274%


def test_a_zero_rate_earns_nothing_and_a_negative_rate_is_refused():
    assert period_rate(0, 12) == 0
    with pytest.raises(ValueError):
        period_rate(-1, 12)


def test_a_year_of_months_grows_ten_thousand_pounds_by_four_percent():
    rates = [period_rate(FOUR, 12)] * 12
    path = simulate_rates(1_000_000, rates, [0] * 12)
    assert abs(path[-1] - 1_040_000) <= 1  # to the penny
    assert path[0] > 1_000_000


def test_contributions_are_added_after_the_months_interest():
    path = simulate_rates(0, [period_rate(FOUR, 12)] * 2, [30_000, 30_000])
    assert path[0] == 30_000  # nothing earned yet on money that has just arrived
    assert path[1] > 60_000 and path[1] < 60_200


def test_the_term_in_force_is_the_latest_one_that_has_started():
    a = RateTerm(D(2026, 1, 1), 45_000, D(2026, 12, 31))
    b = RateTerm(D(2027, 1, 1), 30_000, None)
    assert term_at([b, a], D(2025, 12, 31)) is None
    assert term_at([b, a], D(2026, 6, 1)) == a
    assert term_at([b, a], D(2027, 1, 1)) == b


def test_daily_accrual_over_a_year_matches_the_aer():
    terms = [RateTerm(D(2026, 1, 1), FOUR, None)]
    interest = accrue(1_000_000, D(2026, 1, 1), D(2027, 1, 1), terms)
    assert abs(interest - 40_000) <= 1


def test_accrual_switches_rate_on_the_day_the_next_term_starts():
    terms = [RateTerm(D(2026, 1, 1), FOUR, D(2026, 6, 30)), RateTerm(D(2026, 7, 1), 0, None)]
    half = accrue(1_000_000, D(2026, 1, 1), D(2026, 7, 1), terms)
    assert accrue(1_000_000, D(2026, 1, 1), D(2027, 1, 1), terms) == half  # nothing after July


def test_no_term_in_force_means_no_interest_and_a_backwards_range_is_zero():
    terms = [RateTerm(D(2026, 6, 1), FOUR, None)]
    assert accrue(1_000_000, D(2026, 1, 1), D(2026, 5, 31), terms) == 0
    assert accrue(1_000_000, D(2026, 3, 1), D(2026, 2, 1), terms) == 0


def test_accrual_is_capped_at_a_year_and_a_day():
    terms = [RateTerm(D(2000, 1, 1), FOUR, None)]
    assert accrue(1_000_000, D(2000, 1, 1), D(2020, 1, 1), terms) == accrue(
        1_000_000, D(2000, 1, 1), D(2001, 1, 2), terms
    )


def test_forecast_rates_use_the_term_in_force_and_the_fallback_before_it():
    terms = [RateTerm(D(2026, 3, 1), FOUR, None)]
    months = [D(2026, 1, 31), D(2026, 2, 28), D(2026, 3, 31)]
    fallback = 123
    rates = forecast_rates(terms, months, fallback)
    assert rates == [fallback, fallback, period_rate(FOUR, 12)]
