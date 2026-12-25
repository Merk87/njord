"""Numbers a person types: Njord reads whatever can mean only one thing (a point, or a comma that
cannot be a thousands separator, as the decimal mark; thousands grouped in threes with a space or a
comma) and refuses what could be read two ways, saying what to write instead, never guessing."""

import pytest

from njord.accounts.service import AccountError
from njord.markets.service import parse_price, parse_shares
from njord.money import (
    NumberFormatError,
    RateError,
    parse_percent_ppm,
    parse_typed_amount,
    typed_number,
)


@pytest.mark.parametrize(
    ("text", "plain"),
    [
        ("1500", "1500"),
        ("1500.5", "1500.5"),
        ("1 500", "1500"),
        ("1 500.50", "1500.50"),
        ("1 500.50", "1500.50"),  # a no-break space, as pasted from a web page
        ("1 234 567", "1234567"),  # a narrow no-break space
        ("1,500.50", "1500.50"),
        ("12,345,678", "12345678"),
        ("1,234,567.891", "1234567.891"),
        ("-1,234.5", "-1234.5"),
        ("0.5", "0.5"),
        ("  42  ", "42"),
        ("45,67", "45.67"),  # a comma that cannot be a thousands separator is the decimal mark
        ("1,5", "1.5"),
        ("1 500,50", "1500.50"),
        ("0,1234", "0.1234"),
    ],
)
def test_reads_numbers_that_can_only_mean_one_thing(text, plain):
    assert typed_number(text, decimals=6) == plain


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("45,123", "could be read two ways"),
        ("1 234,567", "could be read two ways"),
        ("1,500", "could be read two ways"),
        ("1.234.567", "Use a point only once"),
        ("1.234,56", "Group thousands with a space"),
        ("12,345,67", "Group thousands in threes"),
        ("12 34", "Group thousands in threes"),
        ("1,50,000", "Group thousands in threes"),
        ("1234 567", "Group thousands in threes"),
        ("5.", "Write the decimals after the point"),
        (".5", "Write a 0 before the point"),
        ("12a", "Write a number"),
        ("", "Write a number"),
        ("1.1234567", "At most 6 decimals"),
    ],
)
def test_refuses_what_could_be_misread_and_says_why(text, reason):
    with pytest.raises(NumberFormatError, match=reason):
        typed_number(text, decimals=6)


def test_refuses_a_minus_where_the_number_cannot_be_negative():
    with pytest.raises(NumberFormatError, match="cannot be negative"):
        typed_number("-5", decimals=2, negative=False)


def test_a_typed_amount_takes_the_currency_s_decimals_and_symbol():
    assert parse_typed_amount("£1,234.50", "GBP") == 123450
    assert parse_typed_amount("1 234.5", "GBP") == 123450
    assert parse_typed_amount("-12", "GBP") == -1200
    with pytest.raises(NumberFormatError, match="GBP amounts have at most 2 decimals"):
        parse_typed_amount("1.500", "GBP")  # one thousand five hundred, written the Spanish way
    with pytest.raises(NumberFormatError, match="JPY amounts have no decimals"):
        parse_typed_amount("1.5", "JPY")
    with pytest.raises(NumberFormatError, match="could be read two ways"):
        parse_typed_amount("1,500", "GBP")


def test_share_prices_and_counts_follow_the_same_rule():
    assert parse_price("1,234.5") == 1_234_500_000
    assert parse_price("31 079.166666") == 31_079_166_666
    assert parse_shares("1 358.333333") == 1_358_333_333
    with pytest.raises(AccountError, match="could be read two ways"):
        parse_price("45,123")
    assert parse_price("45,67") == 45_670_000
    with pytest.raises(AccountError, match="At most 6 decimals"):
        parse_price("31079.166666667")  # used to be cut to six decimals without a word


def test_percentages_follow_the_same_rule():
    assert parse_percent_ppm("3.95%") == 39500
    assert parse_percent_ppm("-1.5") == -15000
    assert parse_percent_ppm("3,95") == 39500
    with pytest.raises(RateError, match="could be read two ways"):
        parse_percent_ppm("3,950")
