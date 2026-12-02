"""Forecast arithmetic: monthly compounding with integer rounding. Projections, never balances."""

from njord.money import PPM, div_half_even

_MAX_DOUBLINGS = 70


def simulate(start: int, annual_growth_ppm: int, contributions: list[int]) -> list[int]:
    """Balance after each month: growth on the opening balance, then the month's contribution."""
    balance = start
    out: list[int] = []
    for contribution in contributions:
        balance += div_half_even(balance * annual_growth_ppm, 12 * PPM) + contribution
        out.append(balance)
    return out


def _final(start: int, growth_ppm: int, base: list[int], extra: int) -> int:
    path = simulate(start, growth_ppm, [c + extra for c in base])
    return path[-1] if path else start


def extra_needed(start: int, target: int, annual_growth_ppm: int, base: list[int]) -> int:
    """Smallest extra monthly amount (>= 0) added to every month so the final balance >= target.

    With no months to save over there is nothing to add; the remaining gap is returned instead.
    """
    if _final(start, annual_growth_ppm, base, 0) >= target:
        return 0
    if not base:
        return target - start
    low, high = 0, max(target - start, 1)
    for _ in range(_MAX_DOUBLINGS):
        if _final(start, annual_growth_ppm, base, high) >= target:
            break
        low, high = high, high * 2
    while low + 1 < high:
        mid = (low + high) // 2
        if _final(start, annual_growth_ppm, base, mid) >= target:
            high = mid
        else:
            low = mid
    return high
