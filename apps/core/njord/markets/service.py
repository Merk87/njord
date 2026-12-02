"""Shares held in an account: positions, closing prices, and the balances they give.

A position says "from this date the account holds N shares of TICKER". Each refresh fetches the
missing closing prices and turns shares x price into balance snapshots (month ends and the latest
day), so net worth, history and the dashboard need nothing special to include them. Those
snapshots carry the `market` source: a real balance the owner types always replaces them.
"""

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from njord.accounts.service import AccountError
from njord.ledger.snapshots import MARKET_SOURCE, NotFound, add_snapshot, fx_rate_as_of
from njord.markets.prices import Getter, MarketError, fetch_range, http_get, valid_ticker
from njord.models import Account, BalanceSnapshot, Position, SecurityPrice
from njord.money import CURRENCY_EXPONENT, convert, div_half_even, exponent

SHARE_SCALE = 10**6
LEAD_DAYS = 7
GAP_SLACK_DAYS = 5
OVERLAP_DAYS = 3  # re-ask for the last days: a close can be revised
MAX_SHARES = 10**9  # a billion shares and ten million a share keep every value inside SQLite
MAX_PRICE = 10**7
KINDS = ("open_market", "rsu")
SIDES = ("buy", "sell")
_SHARES = re.compile(r"^(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,6})?$")


@dataclass
class Refresh:
    prices: int = 0
    errors: list[str] = field(default_factory=list)


def parse_shares(text: str) -> int:
    clean = text.strip()
    if not _SHARES.match(clean):
        raise AccountError("shares must be a number such as 12 or 12.5, with at most 6 decimals")
    whole, _, frac = clean.replace(",", "").partition(".")
    micro = int(whole) * SHARE_SCALE + int(frac.ljust(6, "0") or 0)
    if micro > MAX_SHARES * SHARE_SCALE:
        raise AccountError("that is too many shares")
    return micro


def parse_price(text: str) -> int:
    """A price per share in millionths of a unit. Must be above zero."""
    clean = text.strip()
    if not _SHARES.match(clean):
        raise AccountError("a price is a number such as 30 or 42.12")
    whole, _, frac = clean.replace(",", "").partition(".")
    value = int(whole) * SHARE_SCALE + int(frac.ljust(6, "0") or 0)
    if value <= 0:
        raise AccountError("a price must be above zero")
    if value > MAX_PRICE * SHARE_SCALE:
        raise AccountError("that price is too large")
    return value


def _check_never_negative(lots: list[Position]) -> None:
    """Shares held can never go below zero on any day, counting each kind on its own."""
    by_kind: dict[str, list[Position]] = {}
    for lot in lots:
        by_kind.setdefault(lot.kind, []).append(lot)
    for group in by_kind.values():
        running = 0
        for day in sorted({lot.as_of for lot in group}):
            running += sum(lot.shares_micro for lot in group if lot.as_of == day)
            if running < 0:
                raise AccountError(
                    f"that sells more shares than the account holds on {day.isoformat()}"
                )


def add_position(
    s: Session,
    account_id: int,
    ticker: str,
    as_of: date,
    shares: str,
    kind: str = "open_market",
    side: str = "buy",
    price: str | None = None,
    grant_date: date | None = None,
    grant_price: str | None = None,
) -> Position:
    """Add a lot: shares bought or vested (side "buy") or sold (side "sell") on a day, with the
    price per share when known. A lot dated in the future is a vest still to come: it is worth
    nothing until its day."""
    if kind not in KINDS:
        raise AccountError("the kind of shares is open_market or rsu")
    if side not in SIDES:
        raise AccountError("the side is buy or sell")
    if s.get(Account, account_id) is None:
        raise AccountError("unknown account")
    symbol = ticker.strip().upper()
    if not valid_ticker(symbol):
        raise AccountError("a ticker has letters and digits only, such as ACME")
    micro = parse_shares(shares)
    if micro == 0:
        raise AccountError("a lot needs at least some shares")
    cost = parse_price(price) if price and price.strip() else None
    granted = parse_price(grant_price) if grant_price and grant_price.strip() else None
    if kind != "rsu" and (grant_date is not None or granted is not None):
        raise AccountError("a grant date and grant price are for RSUs")
    if grant_date is not None and grant_date > as_of:
        raise AccountError("the grant cannot be dated after the shares vest")
    row = Position(
        account_id=account_id,
        ticker=symbol,
        kind=kind,
        as_of=as_of,
        shares_micro=micro if side == "buy" else -micro,
        price_scaled=cost,
        grant_date=grant_date,
        grant_price_scaled=granted,
    )
    existing = list(
        s.scalars(
            select(Position).where(Position.account_id == account_id, Position.ticker == symbol)
        )
    )
    _check_never_negative([*existing, row])
    s.add(row)
    s.flush()
    return row


def delete_position(s: Session, position_id: int) -> None:
    row = s.get(Position, position_id)
    if row is None:
        raise NotFound("no such position")
    rest = [
        p
        for p in s.scalars(
            select(Position).where(
                Position.account_id == row.account_id, Position.ticker == row.ticker
            )
        )
        if p.id != row.id
    ]
    _check_never_negative(rest)
    s.delete(row)
    s.flush()


def _price_on(prices: list[tuple[date, int]], on: date) -> int | None:
    """The latest close on or before the day. `prices` is sorted by date."""
    found = None
    for day, close in prices:
        if day > on:
            break
        found = close
    return found


def _shares_on(positions: list[Position], on: date) -> int:
    """Shares held on a day: every lot on or before it, added together."""
    return sum(p.shares_micro for p in positions if p.as_of <= on)


def _month_ends(prices: list[tuple[date, int]], first: date) -> set[date]:
    """The last price day of each month, and the very last day, from `first` on."""
    last_of: dict[tuple[int, int], date] = {}
    for day, _ in prices:
        if day >= first:
            last_of[(day.year, day.month)] = day
    days = set(last_of.values())
    return days


def revalue(s: Session, account: Account, today: date) -> list[str]:
    """Write the account's balance at each month end and the latest day. Returns problems.

    Shares quoted in another currency than the account's are converted at the rate of each day;
    a day with no rate is left out rather than guessed.
    """
    positions = list(s.scalars(select(Position).where(Position.account_id == account.id)))
    problems: list[str] = []
    by_ticker: dict[str, list[Position]] = {}
    for p in positions:
        by_ticker.setdefault(p.ticker, []).append(p)
    series: dict[str, list[tuple[date, int]]] = {}
    quoted: dict[str, str] = {}
    for ticker in by_ticker:
        rows = list(
            s.execute(
                select(SecurityPrice.as_of, SecurityPrice.close_scaled, SecurityPrice.currency)
                .where(SecurityPrice.ticker == ticker)
                .order_by(SecurityPrice.as_of)
            )
        )
        series[ticker] = [(r.as_of, r.close_scaled) for r in rows]
        if rows:
            quoted[ticker] = rows[-1].currency
    dates: set[date] = set()
    for ticker, rows in series.items():
        first = min(p.as_of for p in by_ticker[ticker])
        dates |= _month_ends(rows, first)
        later = [d for d, _ in rows if d >= first]
        if later:
            dates.add(max(later))
    missing: dict[str, date] = {}
    desired: dict[date, int] = {}
    for day in sorted(dates):
        total = 0
        complete = True
        for ticker, held in by_ticker.items():
            shares = _shares_on(held, day)
            close = _price_on(series[ticker], day)
            if not shares or close is None:
                continue
            quote = quoted[ticker]
            minor = div_half_even(shares * close, 10 ** (12 - exponent(quote)))
            if quote != account.currency:
                rate = fx_rate_as_of(s, quote, account.currency, day)
                if rate is None:
                    missing.setdefault(f"{quote}/{account.currency}", day)
                    complete = False
                    break
                minor = convert(minor, quote, account.currency, rate.rate_scaled)
            total += minor
        if complete:
            desired[day] = total
    for day, total in desired.items():
        add_snapshot(s, account.id, day, total, MARKET_SOURCE)
    # A market value this refresh no longer produces (the lot was deleted or moved, shares that
    # have not vested) must not stay behind. Balances the owner typed or imported are never touched.
    for old in s.scalars(
        select(BalanceSnapshot).where(
            BalanceSnapshot.account_id == account.id, BalanceSnapshot.source == MARKET_SOURCE
        )
    ):
        if old.as_of not in desired:
            s.delete(old)
    s.flush()
    for pair, day in missing.items():
        problems.append(
            f"no {pair} rate on or before {day.isoformat()}, so {account.name} is not valued "
            "from then until rates arrive"
        )
    return problems


def revalue_all(s: Session, today: date) -> list[str]:
    problems: list[str] = []
    valued = set(
        s.scalars(select(BalanceSnapshot.account_id).where(BalanceSnapshot.source == MARKET_SOURCE))
    )
    for account_id in sorted({p.account_id for p in s.scalars(select(Position))} | valued):
        account = s.get(Account, account_id)
        if account is not None:
            problems.extend(revalue(s, account, today))
    return problems


def refresh(s: Session, today: date, get: Getter = http_get, *, value: bool = True) -> Refresh:
    """Fetch the missing closing prices of every held ticker and, unless `value` is False,
    revalue the accounts. The scheduler fetches prices first, then exchange rates, then values."""
    result = Refresh()
    positions = list(s.scalars(select(Position)))
    if not positions:
        return result
    for ticker in sorted({p.ticker for p in positions}):
        # A ticker whose lots are all still in the future needs prices all the same.
        first = min(min(p.as_of for p in positions if p.ticker == ticker), today)
        last, earliest = s.execute(
            select(func.max(SecurityPrice.as_of), func.min(SecurityPrice.as_of)).where(
                SecurityPrice.ticker == ticker
            )
        ).one()
        want = first - timedelta(days=LEAD_DAYS)
        ranges = [(last - timedelta(days=OVERLAP_DAYS) if last else want, today)]
        # A lot older than the prices already held needs the earlier prices too. A few days of
        # slack: the first close after a weekend or holiday is not the day asked for.
        if earliest is not None and earliest - want > timedelta(days=GAP_SLACK_DAYS):
            ranges.insert(0, (want, earliest))
        try:
            closes: dict[date, int] = {}
            currency = ""
            for begin, finish in ranges:
                currency, got = fetch_range(get, ticker, begin, finish)
                closes.update(got)
        except MarketError as exc:
            result.errors.append(f"{ticker}: {exc}")
            continue
        if currency not in CURRENCY_EXPONENT:
            result.errors.append(f"{ticker}: it is quoted in {currency}, which Njord cannot value")
            continue
        have = {
            row.as_of: row
            for row in s.scalars(select(SecurityPrice).where(SecurityPrice.ticker == ticker))
        }
        for day, close in closes.items():
            row = have.get(day)
            if row is None:
                s.add(
                    SecurityPrice(ticker=ticker, as_of=day, close_scaled=close, currency=currency)
                )
                result.prices += 1
            elif row.close_scaled != close:
                row.close_scaled = close
                row.currency = currency
                result.prices += 1
        s.commit()  # free SQLite's write lock before the next network wait
    if value:
        result.errors.extend(revalue_all(s, today))
    return result
