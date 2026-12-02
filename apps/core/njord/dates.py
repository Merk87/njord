"""Calendar helpers shared across the modules."""

import calendar
from datetime import UTC, date, datetime


def last_day(year: int, month: int) -> date:
    """The last day of a month."""
    return date(year, month, calendar.monthrange(year, month)[1])


def month_end(day: date) -> date:
    """The last day of the month `day` is in."""
    return last_day(day.year, day.month)


def utc_now() -> datetime:
    """Now in UTC, without a timezone: how the database stores times."""
    return datetime.now(UTC).replace(tzinfo=None)
