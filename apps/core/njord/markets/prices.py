"""Daily closing prices of listed securities from a public chart service.

Yahoo Finance publishes a chart endpoint that needs no key. It is not an official API, so this
is the one place that knows its shape and it is easy to replace. Only a ticker and a date range
leave this machine. Prices are read from decimal text into integers (millionths of a unit),
never floats.
"""

import json
import re
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation

from njord.outbound import FetchError, fetch_text

PRICE_SCALE = 10**6
BASE_URL = "https://query1.finance.yahoo.com/v8/finance/chart"
TIMEOUT_SECONDS = 15
MAX_BYTES = 4_000_000
PENCE = ("GBp", "GBX", "GBx")
_TICKER = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,11}$")

Getter = Callable[[str], str]


class MarketError(Exception):
    """The price service could not be reached or answered something unusable."""


def valid_ticker(ticker: str) -> bool:
    return bool(_TICKER.fullmatch(ticker))


def http_get(url: str) -> str:
    """HTTPS only, this one host, no redirects, capped size and time (see njord.outbound)."""
    try:
        return fetch_text(
            url,
            prefix=BASE_URL + "/",
            max_bytes=MAX_BYTES,
            timeout=TIMEOUT_SECONDS,
            headers={"User-Agent": "njord/1.0 (personal finance)"},
        )
    except FetchError as exc:
        raise MarketError(str(exc)) from None


QUOTE_STEP = Decimal("0.0001")  # exchanges quote to four decimals; more is float noise


def _scaled(text: str) -> int:
    try:
        quoted = Decimal(text).quantize(QUOTE_STEP, rounding=ROUND_HALF_EVEN)
        return int(quoted * PRICE_SCALE)
    except (InvalidOperation, ValueError) as exc:
        raise MarketError("a price could not be read") from exc


def parse_chart(text: str) -> tuple[str, dict[date, int]]:
    """(currency, {day: close in millionths}). Days without a close are left out."""
    try:
        data = json.loads(text, parse_float=str)
        result = data["chart"]["result"][0]
        raw_currency = str(result["meta"]["currency"])
        # London listings are quoted in pence ("GBp", sometimes "GBX"): a hundredth of a pound.
        pence = raw_currency in PENCE
        currency = "GBP" if pence else raw_currency.upper()
        offset = int(result["meta"].get("gmtoffset", 0))
        stamps = result["timestamp"]
        closes = result["indicators"]["quote"][0]["close"]
        out: dict[date, int] = {}
        for stamp, close in zip(stamps, closes, strict=True):
            if close is None:
                continue
            day = datetime.fromtimestamp(int(stamp) + offset, tz=UTC).date()
            scaled = _scaled(str(close))
            out[day] = scaled // 100 if pence else scaled  # a quote has four decimals: exact
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise MarketError("the price service answered something unexpected") from exc
    return currency, out


def fetch_range(get: Getter, ticker: str, start: date, end: date) -> tuple[str, dict[date, int]]:
    if not valid_ticker(ticker):  # it goes into a URL path: never trust what the database holds
        raise MarketError("not a valid ticker")
    first = int(datetime.combine(start, time.min, tzinfo=UTC).timestamp())
    last = int(datetime.combine(end + timedelta(days=1), time.min, tzinfo=UTC).timestamp())
    url = f"{BASE_URL}/{ticker}?period1={first}&period2={last}&interval=1d"
    return parse_chart(get(url))
