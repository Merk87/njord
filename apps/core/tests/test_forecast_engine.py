from njord.forecast.engine import extra_needed, simulate


def test_simulate_adds_contributions_with_no_growth():
    assert simulate(100_000, 0, [10_000, 10_000, 10_000]) == [110_000, 120_000, 130_000]


def test_monthly_growth_is_one_twelfth_of_the_annual_rate_rounded_half_even():
    assert simulate(100_000, 120_000, [0]) == [101_000]  # 12% a year = 1% a month
    assert simulate(150, 120_000, [0]) == [152]  # 1.5 rounds to 2 (half to even)
    assert simulate(250, 120_000, [0]) == [252]  # 2.5 rounds to 2


def test_negative_growth_reduces_the_balance():
    assert simulate(100_000, -120_000, [0]) == [99_000]


def test_extra_needed_is_zero_when_the_target_is_already_reached():
    assert extra_needed(500_000, 400_000, 0, [0] * 12) == 0


def test_extra_needed_without_growth_is_an_even_split_rounded_up():
    assert extra_needed(0, 120_000, 0, [0] * 12) == 10_000
    assert extra_needed(0, 100_000, 0, [0] * 12) == 8_334  # 8,333.33 rounds up so the target is met


def test_extra_needed_is_minimal_with_growth_and_existing_contributions():
    base = [5_000] * 24
    extra = extra_needed(100_000, 1_000_000, 40_000, base)
    assert simulate(100_000, 40_000, [c + extra for c in base])[-1] >= 1_000_000
    assert simulate(100_000, 40_000, [c + extra - 1 for c in base])[-1] < 1_000_000


def test_no_months_means_the_balance_cannot_change():
    assert simulate(10, 0, []) == []
    assert (
        extra_needed(10, 100, 0, []) == 90
    )  # nothing can be saved over zero months: report the gap
