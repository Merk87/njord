"""Daily exchange rates for the currencies the household holds, from a public rate service.

Frankfurter republishes the European Central Bank's reference rates, one per working day, with no
key. The only thing that leaves this machine is a currency pair and a date range: no amounts, no
account details. Rates are read as decimal text into scaled integers, never floats, and a rate
the owner typed by hand is never replaced.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from njord.ledger.snapshots import set_fx_rate
from njord.models import Account, BalanceSnapshot, BankTransaction, FxRate, Position, SecurityPrice
from njord.money import MoneyError, parse_rate
from njord.outbound import FetchError, fetch_text

SOURCE = "ecb"
BASE_URL = "https://api.frankfurter.dev/v1"
CHUNK_DAYS = 90  # the service thins out longer ranges, so ask in pieces
GAP_SLACK_DAYS = 5  # the first rate after a weekend or holiday is not the day asked for
LEAD_DAYS = 7  # start a week early so a weekend before the first balance has a rate
TIMEOUT_SECONDS = 15
MAX_BYTES = 2_000_000
_CODE = re.compile(r"^[A-Z]{3}$")

Getter = Callable[[str], str]


class FxFetchError(Exception):
    """The rate service could not be reached or answered something unusable."""


@dataclass
class Refresh:
    added: int = 0
    errors: list[str] = field(default_factory=list)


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
        raise FxFetchError(str(exc)) from None


def parse_series(text: str, quote: str) -> dict[date, int]:
    """{day: scaled rate}. Numbers stay text until `parse_rate`, so no float is ever made."""
    try:
        data = json.loads(text, parse_float=str)
        rates = data["rates"]
        out: dict[date, int] = {}
        if rates and all(isinstance(v, dict) for v in rates.values()):
            for day, row in rates.items():
                out[date.fromisoformat(day)] = parse_rate(str(row[quote]))
        elif rates:
            out[date.fromisoformat(data["date"])] = parse_rate(str(rates[quote]))
    except (ValueError, KeyError, TypeError, MoneyError) as exc:
        raise FxFetchError("the rate service answered something unexpected") from exc
    return out


def _chunks(start: date, end: date):
    while start <= end:
        stop = min(start + timedelta(days=CHUNK_DAYS - 1), end)
        yield start, stop
        start = stop + timedelta(days=1)


def first_needed(s: Session, currency: str) -> date | None:
    """The first date a figure in `currency` needs a rate: a balance, a payment or a share lot."""
    ids = select(Account.id).where(Account.currency == currency)
    firsts = [
        s.scalar(
            select(func.min(BalanceSnapshot.as_of)).where(BalanceSnapshot.account_id.in_(ids))
        ),
        s.scalar(
            select(func.min(BankTransaction.posted_on)).where(BankTransaction.account_id.in_(ids))
        ),
    ]
    tickers = select(SecurityPrice.ticker).where(SecurityPrice.currency == currency)
    firsts.append(s.scalar(select(func.min(Position.as_of)).where(Position.ticker.in_(tickers))))
    known = [d for d in firsts if d is not None]
    return min(known) if known else None


def foreign_currencies(s: Session, reporting: str) -> list[str]:
    """Currencies of accounts, and of the shares held (a pound account can hold dollar shares)."""
    return sorted(
        {a.currency for a in s.scalars(select(Account)) if a.currency != reporting}
        | {c for c in s.scalars(select(SecurityPrice.currency).distinct()) if c != reporting}
    )


def missing_rates(s: Session, reporting: str) -> list[dict]:
    """Each foreign currency with no rate into `reporting` from the date it is first needed:
    what changing the general currency asks for, typed by hand or fetched on request."""
    out = []
    for currency in foreign_currencies(s, reporting):
        first = first_needed(s, currency)
        if first is None:
            continue
        pair = ((FxRate.base == currency) & (FxRate.quote == reporting)) | (
            (FxRate.base == reporting) & (FxRate.quote == currency)
        )
        earliest = s.scalar(select(func.min(FxRate.as_of)).where(pair))
        if earliest is None or earliest - first > timedelta(days=GAP_SLACK_DAYS):
            out.append({"currency": currency, "needed_from": first, "rates_from": earliest})
    return out


def refresh(s: Session, today: date, get: Getter, reporting: str) -> Refresh:
    """Fetch the missing days of every foreign currency into `reporting`. Safe to repeat."""
    result = Refresh()
    for currency in foreign_currencies(s, reporting):
        if not _CODE.fullmatch(currency):
            continue
        first = first_needed(s, currency)
        if first is None:
            continue
        pair = f"{currency}/{reporting}"
        last = s.scalar(
            select(func.max(FxRate.as_of)).where(
                FxRate.base == currency, FxRate.quote == reporting, FxRate.source == SOURCE
            )
        )
        want = first - timedelta(days=LEAD_DAYS)
        earliest = s.scalar(
            select(func.min(FxRate.as_of)).where(
                FxRate.base == currency, FxRate.quote == reporting, FxRate.source == SOURCE
            )
        )
        # New days, plus the gap before the oldest stored rate when something needs older ones
        # (a share lot dated before the rates we hold).
        ranges = [(last if last is not None else want, today)]
        if earliest is not None and earliest - want > timedelta(days=GAP_SLACK_DAYS):
            ranges.insert(0, (want, earliest))
        have = set(
            s.scalars(
                select(FxRate.as_of).where(FxRate.base == currency, FxRate.quote == reporting)
            )
        )
        try:
            for begin, finish in ranges:
                for a, b in _chunks(begin, finish):
                    span = f"{a.isoformat()}..{b.isoformat()}"
                    url = f"{BASE_URL}/{span}?base={currency}&symbols={reporting}"
                    series = parse_series(get(url), reporting)
                    for day, rate in series.items():
                        if day not in have:
                            set_fx_rate(s, day, currency, reporting, rate, SOURCE)
                            have.add(day)
                            result.added += 1
                    # Release SQLite's write lock before the next network wait, so web requests
                    # are never blocked behind a slow rate service. Rates are idempotent.
                    s.commit()
        except FxFetchError as exc:
            result.errors.append(f"{pair}: {exc}")
    return result
