"""Money primitives. Integers only: amounts are minor units, FX rates are scaled integers.

No float and no true division anywhere in this module (enforced by tests/test_no_floats.py).
"""

import re
from collections.abc import Iterable, Sequence

RATE_SCALE = 10**8
BASIS_POINTS = 10_000
# Larger values lose precision as JSON numbers in the browser and overflow SQLite integers.
MAX_MINOR = 2**53 - 1
MAX_RATE_SCALED = 1_000_000 * RATE_SCALE

CURRENCY_EXPONENT: dict[str, int] = {
    "GBP": 2,
    "USD": 2,
    "EUR": 2,
    "CHF": 2,
    "CAD": 2,
    "AUD": 2,
    "NZD": 2,
    "SEK": 2,
    "NOK": 2,
    "DKK": 2,
    "PLN": 2,
    "CZK": 2,
    "HKD": 2,
    "SGD": 2,
    "AED": 2,
    "JPY": 0,
    "KWD": 3,
}


class MoneyError(ValueError):
    pass


class UnknownCurrency(MoneyError):
    pass


class AmountError(MoneyError):
    pass


class RateError(MoneyError):
    pass


class AllocationError(MoneyError):
    pass


def exponent(currency: str) -> int:
    try:
        return CURRENCY_EXPONENT[currency]
    except KeyError:
        raise UnknownCurrency(f"unknown currency: {currency!r}") from None


_AMOUNT_RE = re.compile(r"^(?P<sign>[+-])?(?P<int>\d{1,3}(?:,\d{3})+|\d+)(?:\.(?P<frac>\d+))?$")
_SYMBOLS = ("£", "$", "€", "¥", " ", " ")


def parse_amount(text: str, currency: str) -> int:
    """Parse a human amount such as '£1,234.50' or '(500.00)' into minor units."""
    exp = exponent(currency)
    s = text.strip()
    negative_parens = s.startswith("(") and s.endswith(")")
    if negative_parens:
        s = s[1:-1]
    for symbol in _SYMBOLS:
        s = s.replace(symbol, "")
    match = _AMOUNT_RE.match(s)
    if not match:
        raise AmountError(f"not a valid amount: {text!r}")
    frac = match.group("frac") or ""
    if len(frac) > exp:
        raise AmountError(f"too many decimal places for {currency}: {text!r}")
    whole = match.group("int").replace(",", "")
    minor = int(whole + frac.ljust(exp, "0"))
    if minor > MAX_MINOR:
        raise AmountError(f"amount is too large: {text!r}")
    if match.group("sign") == "-" or negative_parens:
        minor = -minor
    return minor


def format_amount(minor: int, currency: str) -> str:
    """Plain decimal string without symbol or thousands separators."""
    exp = exponent(currency)
    sign = "-" if minor < 0 else ""
    digits = str(abs(minor))
    if exp == 0:
        return f"{sign}{digits}"
    digits = digits.rjust(exp + 1, "0")
    return f"{sign}{digits[:-exp]}.{digits[-exp:]}"


_RATE_RE = re.compile(r"^(?P<int>\d+)(?:\.(?P<frac>\d{1,8}))?$")


def parse_rate(text: str) -> int:
    """Parse an FX rate (destination units per one source unit) into a scaled integer."""
    match = _RATE_RE.match(text.strip())
    if not match:
        raise RateError(f"not a valid rate: {text!r}")
    frac = (match.group("frac") or "").ljust(8, "0")
    scaled = int(match.group("int")) * RATE_SCALE + int(frac)
    if scaled <= 0:
        raise RateError("rate must be positive")
    if scaled > MAX_RATE_SCALED:
        raise RateError("rate is too large")
    return scaled


def div_half_even(numerator: int, denominator: int) -> int:
    """Integer division rounding half to even; the denominator must be positive."""
    if denominator <= 0:
        raise MoneyError("denominator must be positive")
    quotient, remainder = divmod(abs(numerator), denominator)
    twice = 2 * remainder
    if twice > denominator or (twice == denominator and quotient % 2 == 1):
        quotient += 1
    return -quotient if numerator < 0 else quotient


def median(values: Iterable[int]) -> int:
    """The middle value; for an even count the half-even mean of the middle two. Integers only."""
    ordered = sorted(values)
    n = len(ordered)
    if n == 0:
        raise MoneyError("median of no values")
    if n % 2:
        return ordered[n // 2]
    return div_half_even(ordered[n // 2 - 1] + ordered[n // 2], 2)


def convert(minor: int, source: str, destination: str, rate_scaled: int) -> int:
    """Convert minor units using a scaled rate (destination per source). Half-even rounding."""
    if source == destination:
        return minor
    if rate_scaled <= 0:
        raise RateError("rate must be positive")
    diff = exponent(destination) - exponent(source)
    numerator = minor * rate_scaled * 10 ** max(diff, 0)
    denominator = RATE_SCALE * 10 ** max(-diff, 0)
    return div_half_even(numerator, denominator)


def allocate(amount_minor: int, shares_bp: Sequence[int]) -> list[int]:
    """Split an amount by basis-point shares so the parts sum exactly (largest remainder).

    Ties go to the lowest index, so the result is deterministic.
    """
    if not shares_bp or sum(shares_bp) != BASIS_POINTS:
        raise AllocationError("shares must sum to 10000 basis points")
    if any(share < 0 for share in shares_bp):
        raise AllocationError("shares must not be negative")
    parts: list[int] = []
    remainders: list[int] = []
    for share in shares_bp:
        quotient, remainder = divmod(amount_minor * share, BASIS_POINTS)
        parts.append(quotient)
        remainders.append(remainder)
    leftover = amount_minor - sum(parts)
    order = sorted(range(len(parts)), key=lambda i: (-remainders[i], i))
    for index in order[:leftover]:
        parts[index] += 1
    return parts


def invert_rate(rate_scaled: int) -> int:
    """Return the reciprocal rate (scaled), rounded half-even."""
    if rate_scaled <= 0:
        raise RateError("rate must be positive")
    return div_half_even(RATE_SCALE * RATE_SCALE, rate_scaled)


def format_rate(rate_scaled: int) -> str:
    whole, frac = divmod(rate_scaled, RATE_SCALE)
    return f"{whole}.{frac:08d}"


PPM = 1_000_000
_PERCENT_RE = re.compile(r"^(?P<sign>-)?(?P<int>\d{1,3})(?:\.(?P<frac>\d{1,4}))?%?$")


def parse_percent_ppm(text: str) -> int:
    """Parse a percentage such as '3.95' or '3.95%' into parts per million (3.95% -> 39500)."""
    match = _PERCENT_RE.match(text.strip())
    if not match:
        raise RateError(f"not a valid percentage: {text!r}")
    value = int(match.group("int")) * 10_000 + int((match.group("frac") or "").ljust(4, "0"))
    return -value if match.group("sign") else value


def format_ppm(ppm: int) -> str:
    """Format parts per million as a percentage with at least two decimals (39500 -> '3.95')."""
    whole, frac = divmod(abs(ppm), 10_000)
    decimals = f"{frac:04d}".rstrip("0").ljust(2, "0")
    return f"{'-' if ppm < 0 else ''}{whole}.{decimals}"
