"""An RSU package vests in blocks: a share of the total on each of several dates.

"33% each year for three years" is three lots, one a year, that add up to the package exactly:
every block but the last is rounded down to a millionth of a share and the last takes the rest.
"""

import calendar
import re
from datetime import date

from sqlalchemy.orm import Session

from njord.accounts.service import AccountError
from njord.markets.service import SHARE_SCALE, add_position, parse_price, parse_shares
from njord.models import Position

EVERY_MONTHS = (1, 3, 6, 12)
MAX_BLOCKS = 60
_PERCENT = re.compile(r"^\d{1,3}(?:\.\d{1,2})?$")


def add_months(day: date, months: int) -> date:
    """The same day of the month `months` later, or the month's last day when it is shorter."""
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def _basis_points(text: str) -> int:
    clean = text.strip().rstrip("%").strip()
    if not _PERCENT.match(clean):
        raise AccountError("a percentage is a number such as 33 or 33.5")
    whole, _, frac = clean.partition(".")
    return int(whole) * 100 + int(frac.ljust(2, "0") or 0)


def schedule(
    total_micro: int,
    first_vest: date,
    every_months: int,
    *,
    blocks: int | None = None,
    percents: list[str] | None = None,
) -> list[tuple[date, int]]:
    """[(vest date, shares in millionths)] for the whole package."""
    if total_micro <= 0:
        raise AccountError("a package needs some shares")
    if every_months not in EVERY_MONTHS:
        raise AccountError("blocks vest every 1, 3, 6 or 12 months")
    if percents:
        points = [_basis_points(p) for p in percents]
        if sum(points) != 10_000:
            raise AccountError("the percentages must add up to 100")
        count = len(points)
    else:
        if blocks is None:
            raise AccountError("say how many blocks or give the percentages")
        count = blocks
        points = []
    if not 1 <= count <= MAX_BLOCKS:
        raise AccountError(f"a package has between 1 and {MAX_BLOCKS} blocks")
    if points:
        sizes = [total_micro * bp // 10_000 for bp in points[:-1]]
    else:
        sizes = [total_micro // count] * (count - 1)
    sizes.append(total_micro - sum(sizes))
    return [(add_months(first_vest, i * every_months), size) for i, size in enumerate(sizes)]


def shares_text(micro: int) -> str:
    whole, frac = divmod(micro, SHARE_SCALE)
    digits = str(frac).rjust(6, "0").rstrip("0")
    return f"{whole}.{digits}" if digits else str(whole)


def create_package(
    s: Session,
    account_id: int,
    ticker: str,
    total: str,
    first_vest: date,
    every_months: int,
    *,
    blocks: int | None = None,
    percents: list[str] | None = None,
    grant_date: date | None = None,
    grant_price: str | None = None,
) -> list[Position]:
    """Add one RSU lot per block. Everything is checked before the first lot is added."""
    lots = schedule(parse_shares(total), first_vest, every_months, blocks=blocks, percents=percents)
    if grant_price and grant_price.strip():
        parse_price(grant_price)
    if grant_date is not None and grant_date > lots[0][0]:
        raise AccountError("the grant cannot be dated after the first vest")
    return [
        add_position(
            s,
            account_id,
            ticker,
            day,
            shares_text(shares),
            kind="rsu",
            grant_date=grant_date,
            grant_price=grant_price,
        )
        for day, shares in lots
        if shares > 0
    ]
