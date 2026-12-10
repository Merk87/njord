import pytest
from hypothesis import given
from hypothesis import strategies as st

from njord.money import (
    RATE_SCALE,
    AllocationError,
    AmountError,
    RateError,
    UnknownCurrency,
    allocate,
    convert,
    exponent,
    format_amount,
    parse_amount,
    parse_rate,
)


def test_exponents():
    assert exponent("GBP") == 2
    assert exponent("JPY") == 0
    assert exponent("KWD") == 3
    with pytest.raises(UnknownCurrency):
        exponent("XXX")


@pytest.mark.parametrize(
    "text,currency,expected",
    [
        ("1,234.50", "GBP", 123450),
        ("£1,234.50", "GBP", 123450),
        ("(500.00)", "GBP", -50000),
        ("-0.01", "GBP", -1),
        ("+5", "GBP", 500),
        ("0.1", "GBP", 10),
        ("  12.00  ", "USD", 1200),
        ("-£1,234.50", "GBP", -123450),
        ("1000", "JPY", 1000),
        ("1.234", "KWD", 1234),
        ("1234567890.99", "GBP", 123456789099),
    ],
)
def test_parse_amount_valid(text, currency, expected):
    assert parse_amount(text, currency) == expected


@pytest.mark.parametrize(
    "text,currency",
    [
        ("1234.567", "GBP"),
        ("10.5", "JPY"),
        ("", "GBP"),
        ("abc", "GBP"),
        ("1e3", "GBP"),
        ("NaN", "GBP"),
        ("12,34.00", "GBP"),
        ("1.2.3", "GBP"),
        ("--5", "GBP"),
    ],
)
def test_parse_amount_rejects(text, currency):
    with pytest.raises(AmountError):
        parse_amount(text, currency)


def test_format_amount():
    assert format_amount(123450, "GBP") == "1234.50"
    assert format_amount(-5, "GBP") == "-0.05"
    assert format_amount(0, "GBP") == "0.00"
    assert format_amount(1000, "JPY") == "1000"
    assert format_amount(1234, "KWD") == "1.234"


@given(st.integers(min_value=-(10**15), max_value=10**15))
def test_format_then_parse_roundtrips(minor):
    assert parse_amount(format_amount(minor, "GBP"), "GBP") == minor


def test_parse_rate():
    assert RATE_SCALE == 10**8
    assert parse_rate("0.79") == 79_000_000
    assert parse_rate("1") == 100_000_000
    assert parse_rate("150.12345678") == 15_012_345_678
    for bad in ["0", "-1", "1.123456789", "abc", "", "1e2"]:
        with pytest.raises(RateError):
            parse_rate(bad)


def test_convert_basic_and_exponent_change():
    assert convert(10000, "USD", "GBP", parse_rate("0.79")) == 7900
    assert convert(10000, "USD", "JPY", parse_rate("150")) == 15000
    assert convert(15000, "JPY", "USD", parse_rate("0.00666667")) == 10000  # 100.00 USD
    assert convert(1234, "GBP", "GBP", RATE_SCALE) == 1234


def test_convert_rounds_half_even_symmetrically():
    half = parse_rate("0.5")
    assert convert(5, "USD", "GBP", half) == 2
    assert convert(7, "USD", "GBP", half) == 4
    assert convert(-5, "USD", "GBP", half) == -2
    assert convert(-7, "USD", "GBP", half) == -4


def test_allocate_examples():
    assert allocate(3, [5000, 5000]) == [2, 1]
    assert allocate(10000, [6000, 4000]) == [6000, 4000]
    assert allocate(100, [3334, 3333, 3333]) == [34, 33, 33]
    assert allocate(0, [5000, 5000]) == [0, 0]


def test_allocate_requires_shares_summing_to_10000():
    with pytest.raises(AllocationError):
        allocate(100, [5000, 4999])
    with pytest.raises(AllocationError):
        allocate(100, [])


@given(
    st.integers(min_value=-(10**13), max_value=10**13),
    st.lists(st.integers(min_value=1, max_value=9999), min_size=1, max_size=6),
)
def test_allocate_always_sums_to_amount(amount, raw):
    total = sum(raw)
    # normalise to basis points summing exactly to 10000
    shares = [max(1, r * 10000 // total) for r in raw]
    shares[0] += 10000 - sum(shares)
    if shares[0] < 1:
        return
    parts = allocate(amount, shares)
    assert sum(parts) == amount
    for part, share in zip(parts, shares, strict=True):
        exact = amount * share / 10000
        assert abs(part - exact) <= 1 + len(shares)


def test_invert_rate():
    from njord.money import invert_rate

    assert invert_rate(parse_rate("0.5")) == parse_rate("2")
    assert invert_rate(parse_rate("0.79")) == 126_582_278  # 1.26582278 (half-even at 8dp)
    with pytest.raises(RateError):
        invert_rate(0)


def test_format_rate():
    from njord.money import format_rate

    assert format_rate(parse_rate("0.8")) == "0.80000000"
    assert format_rate(parse_rate("150.12345678")) == "150.12345678"
    assert format_rate(1) == "0.00000001"


def test_amounts_and_rates_beyond_safe_limits_are_rejected():
    assert parse_amount("90071992547409.91", "GBP") == 9_007_199_254_740_991  # 2**53 - 1, the cap
    for too_big in ["90071992547409.92", "99999999999999999999999999.00", "-90071992547409.92"]:
        with pytest.raises(AmountError):
            parse_amount(too_big, "GBP")
    assert parse_rate("1000000") == 1_000_000 * RATE_SCALE
    with pytest.raises(RateError):
        parse_rate("1000001")


def test_percent_to_parts_per_million_and_back():
    from njord.money import format_ppm, parse_percent_ppm

    assert parse_percent_ppm("3.95") == 39_500
    assert parse_percent_ppm("3.95%") == 39_500
    assert parse_percent_ppm("0.0001") == 1
    assert parse_percent_ppm("-1.5") == -15_000
    assert format_ppm(39_500) == "3.95"
    assert format_ppm(40_000) == "4.00"
    assert format_ppm(-15_000) == "-1.50"
    assert format_ppm(1) == "0.0001"


@pytest.mark.parametrize("bad", ["", "abc", "3,500", "3.12345", "1000.1", "--1"])
def test_percent_rejects_malformed_input(bad):
    from njord.money import RateError, parse_percent_ppm

    with pytest.raises(RateError):
        parse_percent_ppm(bad)


def test_median_stays_in_integers_and_rounds_the_middle_half_to_even():
    from njord.money import MoneyError, median

    assert median([300, 100, 200]) == 200
    assert median([1001, 1002]) == 1002  # 1001.5 rounds half to even, never truncates to 1001
    assert median([1000, 1003]) == 1002  # 1001.5 again from a different pair
    assert median(x for x in [7]) == 7
    with pytest.raises(MoneyError):
        median([])
