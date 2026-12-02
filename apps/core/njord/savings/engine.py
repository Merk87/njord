"""Interest on fixed-rate savings and cash ISAs, in integer arithmetic.

Rates are AER (the annual rate after compounding) in parts per million. Interest accrues daily
and compounds, so a year at 4.00% AER turns 10,000.00 into 10,400.00 whatever the crediting
schedule. Period rates are held at a scale of 10**12 and balances are carried unrounded inside
a calculation, so rounding to the penny happens once per reported figure.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache

from njord.money import PPM, div_half_even

SCALE = 10**12
MAX_ACCRUAL_DAYS = 366
DAYS_IN_YEAR = 365


@dataclass(frozen=True)
class RateTerm:
    effective_from: date
    aer_ppm: int
    fixed_until: date | None = None


@lru_cache(maxsize=512)
def period_rate(aer_ppm: int, periods_per_year: int) -> int:
    """The rate per period (scaled by 10**12) that compounds to the AER over a year.

    The largest x with (1 + x) ** periods <= 1 + AER, found exactly by bisection on integers.
    """
    if aer_ppm < 0:
        raise ValueError("a savings rate cannot be negative")
    target = SCALE ** (periods_per_year - 1) * (SCALE + aer_ppm * (SCALE // PPM))
    low, high = 0, aer_ppm * (SCALE // PPM) + 1
    while low + 1 < high:
        mid = (low + high) // 2
        if (SCALE + mid) ** periods_per_year <= target:
            low = mid
        else:
            high = mid
    return low


def term_at(terms: list[RateTerm], on: date) -> RateTerm | None:
    chosen: RateTerm | None = None
    for term in sorted(terms, key=lambda t: t.effective_from):
        if term.effective_from <= on:
            chosen = term
    return chosen


def simulate_rates(start: int, rates: list[int], contributions: list[int]) -> list[int]:
    """Balance after each month: that month's rate on the opening balance, then the contribution."""
    scaled = start * SCALE
    out: list[int] = []
    for rate, contribution in zip(rates, contributions, strict=True):
        scaled += div_half_even(scaled * rate, SCALE) + contribution * SCALE
        out.append(div_half_even(scaled, SCALE))
    return out


def forecast_rates(terms: list[RateTerm], month_ends: list[date], fallback: int) -> list[int]:
    """Monthly rate for each projected month end; `fallback` where no term has started yet."""
    rates = []
    for end in month_ends:
        term = term_at(terms, end)
        rates.append(period_rate(term.aer_ppm, 12) if term else fallback)
    return rates


def accrue(balance: int, start: date, end: date, terms: list[RateTerm]) -> int:
    """Estimated interest earned on `balance` over (start, end], at most a year and a day."""
    days = min((end - start).days, MAX_ACCRUAL_DAYS)
    if days <= 0 or balance <= 0:
        return 0
    scaled = balance * SCALE
    for i in range(1, days + 1):
        term = term_at(terms, start + timedelta(days=i))
        if term is not None and term.aer_ppm:
            scaled += div_half_even(scaled * period_rate(term.aer_ppm, DAYS_IN_YEAR), SCALE)
    return div_half_even(scaled - balance * SCALE, SCALE)
