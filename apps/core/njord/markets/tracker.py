"""What the Markets page shows: shares held, and foreign cash, with their value in pounds."""

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.ledger.snapshots import fx_rate_as_of
from njord.markets.service import SHARE_SCALE, _price_on, _shares_on
from njord.models import Account, BalanceSnapshot, BankTransaction, Position, SecurityPrice
from njord.money import RATE_SCALE, convert, div_half_even, exponent


def _text(scaled: int, scale: int) -> str:
    """A scaled integer as plain decimal text without trailing zeros: 42120000 -> "42.12"."""
    whole, frac = divmod(scaled, scale)
    digits = str(frac).rjust(len(str(scale)) - 1, "0").rstrip("0")
    return f"{whole}.{digits}" if digits else str(whole)


def _home(
    s: Session, minor: int, currency: str, on: date, reporting: str
) -> tuple[int | None, int | None]:
    """(value in the general currency, the rate used) on a day; (None, None) without a rate."""
    if currency == reporting:
        return minor, RATE_SCALE
    rate = fx_rate_as_of(s, currency, reporting, on)
    if rate is None:
        return None, None
    return convert(minor, currency, reporting, rate.rate_scaled), rate.rate_scaled


def _signed_text(scaled: int, scale: int) -> str:
    return ("-" if scaled < 0 else "") + _text(abs(scaled), scale)


def _upcoming(held: list[Position], today: date, close: int, exp: int) -> list[dict]:
    """Lots dated after today: what each adds, the total then, and what the addition is worth
    at the latest price. Not counted anywhere until the day comes."""
    out = []
    for line in sorted(held, key=lambda p: p.as_of):
        if line.as_of <= today or line.shares_micro <= 0:
            continue
        out.append(
            {
                "on": line.as_of,
                "shares": _text(_shares_on(held, line.as_of), SHARE_SCALE),
                "added": _text(line.shares_micro, SHARE_SCALE),
                "value_minor": div_half_even(line.shares_micro * close, 10 ** (12 - exp)),
            }
        )
    return out


def _lots(held: list[Position], today: date, close: int, exp: int) -> list[dict]:
    """Every lot of a holding, oldest first, with whether it has vested and what it is worth at
    the latest price (sales have no value). This is the whole schedule, past and to come."""
    out = []
    for p in sorted(held, key=lambda p: (p.as_of, p.id)):
        out.append(
            {
                "id": p.id,
                "on": p.as_of,
                "shares": _signed_text(p.shares_micro, SHARE_SCALE),
                "vested": p.as_of <= today,
                "price": None if p.price_scaled is None else _text(p.price_scaled, SHARE_SCALE),
                "grant_date": p.grant_date,
                "grant_price": (
                    None
                    if p.grant_price_scaled is None
                    else _text(p.grant_price_scaled, SHARE_SCALE)
                ),
                "value_minor": (
                    div_half_even(p.shares_micro * close, 10 ** (12 - exp))
                    if p.shares_micro > 0
                    else None
                ),
            }
        )
    return out


def _grant_gain(held: list[Position], kind: str, last_close: int, exp: int) -> int | None:
    """RSUs only: how far the package is above its grant price, over every lot that has one,
    vested or not. The grant price is the share price when the package was granted."""
    if kind != "rsu":
        return None
    lots = [p for p in held if p.grant_price_scaled is not None and p.shares_micro > 0]
    if not lots:
        return None
    total = sum(p.shares_micro * (last_close - p.grant_price_scaled) for p in lots)
    return div_half_even(total, 10 ** (12 - exp))


def _cost(
    s: Session,
    held: list[Position],
    today: date,
    prices: list[tuple[date, int]],
    quote: str,
    reporting: str,
):
    """Cost of the shares still held, by the average price paid (a sale takes its share of it).

    A lot without a price uses that day's closing price and marks the cost as estimated. The cost
    in the general currency converts each lot at the rate of its own day. Returns (cost, cost in
    the general currency or None, estimated, complete).
    """
    exp = exponent(quote)
    cost = 0
    home: int | None = 0
    estimated = False
    held_shares = 0
    for lot in sorted(
        (p for p in held if p.as_of <= today), key=lambda p: (p.as_of, p.shares_micro < 0)
    ):
        if lot.shares_micro > 0:
            unit = lot.price_scaled
            if unit is None:
                unit = _price_on(prices, lot.as_of)
                estimated = True
            if unit is None:
                return None, None, True, False
            minor = div_half_even(lot.shares_micro * unit, 10 ** (12 - exp))
            cost += minor
            if home is not None:
                at_home, _ = _home(s, minor, quote, lot.as_of, reporting)
                home = None if at_home is None else home + at_home
            held_shares += lot.shares_micro
        else:
            sold = -lot.shares_micro
            if held_shares:
                cost -= div_half_even(cost * sold, held_shares)
                if home is not None:
                    home -= div_half_even(home * sold, held_shares)
            held_shares -= sold
    return cost, home, estimated, True


def _holdings(s: Session, today: date, days: int, reporting: str) -> list[dict]:
    positions = list(s.scalars(select(Position)))
    groups: dict[tuple[int, str, str], list[Position]] = {}
    for p in positions:
        groups.setdefault((p.account_id, p.ticker, p.kind), []).append(p)
    out = []
    for (account_id, ticker, kind), held in groups.items():
        account = s.get(Account, account_id)
        rows = list(
            s.execute(
                select(SecurityPrice.as_of, SecurityPrice.close_scaled, SecurityPrice.currency)
                .where(SecurityPrice.ticker == ticker, SecurityPrice.as_of <= today)
                .order_by(SecurityPrice.as_of)
            )
        )
        if account is None or not rows:
            continue
        quote = rows[-1].currency
        exp = exponent(quote)
        prices = [(r.as_of, r.close_scaled) for r in rows]
        last_day, last_close = prices[-1]
        shares = _shares_on(held, today)
        value = div_half_even(shares * last_close, 10 ** (12 - exp))
        value_home = _home(s, value, quote, today, reporting)[0]
        series = []
        for day, close in prices:
            if day < today - timedelta(days=days):
                continue
            minor = div_half_even(_shares_on(held, day) * close, 10 ** (12 - exp))
            series.append(
                {
                    "date": day,
                    "price": _text(close, SHARE_SCALE),
                    "value_minor": minor,
                    "value_reporting_minor": _home(s, minor, quote, day, reporting)[0],
                }
            )
        cost, cost_home, estimated, complete = _cost(s, held, today, prices, quote, reporting)
        upcoming = _upcoming(held, today, last_close, exp)
        out.append(
            {
                "account_id": account.id,
                "account_name": account.name,
                "ticker": ticker,
                "kind": kind,
                "upcoming": upcoming,
                "lots": _lots(held, today, last_close, exp),
                "unvested_shares": _text(
                    sum(p.shares_micro for p in held if p.as_of > today and p.shares_micro > 0),
                    SHARE_SCALE,
                ),
                "unvested_value_minor": sum(u["value_minor"] for u in upcoming),
                "unvested_value_reporting_minor": _home(
                    s, sum(u["value_minor"] for u in upcoming), quote, today, reporting
                )[0],
                "grant_gain_minor": _grant_gain(held, kind, last_close, exp),
                "currency": quote,
                "shares": _text(shares, SHARE_SCALE),
                "price": _text(last_close, SHARE_SCALE),
                "price_on": last_day,
                "value_minor": value,
                "value_reporting_minor": value_home,
                "cost_minor": cost if complete else None,
                "cost_reporting_minor": cost_home if complete else None,
                "cost_estimated": estimated,
                "gain_minor": value - cost if complete and cost is not None else None,
                "gain_reporting_minor": (
                    value_home - cost_home
                    if complete and cost_home is not None and value_home is not None
                    else None
                ),
                "series": series,
            }
        )
    return sorted(out, key=lambda h: (h["kind"] != "open_market", h["account_name"], h["ticker"]))


def _balances(s: Session, account: Account, days: list[date]) -> list[int | None]:
    """The balance on each day: the nearest recorded balance, moved by the entries in between."""
    snaps = sorted(
        (b.as_of, b.amount_minor)
        for b in s.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id == account.id))
    )
    if not snaps:
        return [None] * len(days)
    entries = [
        (t.posted_on, t.amount_minor)
        for t in s.scalars(select(BankTransaction).where(BankTransaction.account_id == account.id))
    ]
    out: list[int | None] = []
    for day in days:
        before = [x for x in snaps if x[0] <= day]
        after = [x for x in snaps if x[0] > day]
        prev = before[-1] if before else None
        nxt = after[0] if after else None
        if prev is not None and (nxt is None or (day - prev[0]) <= (nxt[0] - day)):
            out.append(prev[1] + sum(a for d, a in entries if prev[0] < d <= day))
        elif nxt is not None:
            out.append(nxt[1] - sum(a for d, a in entries if day < d <= nxt[0]))
        else:
            out.append(None)
    return out


def _foreign(s: Session, today: date, days: int, reporting: str) -> list[dict]:
    held = {p.account_id for p in s.scalars(select(Position))}
    window = [today - timedelta(days=n) for n in range(days, -1, -1)]
    out = []
    for account in s.scalars(select(Account).where(Account.currency != reporting)):
        if account.id in held or account.status != "active":
            continue
        balances = _balances(s, account, window)
        if not any(balances):
            continue
        series = []
        for day, native in zip(window, balances, strict=True):
            native = native or 0
            home, rate = _home(s, native, account.currency, day, reporting)
            series.append(
                {
                    "date": day,
                    "native_minor": native,
                    "rate": None if rate is None else _text(rate, RATE_SCALE),
                    "reporting_minor": home,
                }
            )
        now = series[-1]
        since = series[0]["date"]
        for before, after in zip(series, series[1:], strict=False):
            if after["native_minor"] != before["native_minor"]:
                since = after["date"]
        then = next(p for p in series if p["date"] == since)
        effect = None
        if now["reporting_minor"] is not None and then["rate"] is not None:
            rate_then = fx_rate_as_of(s, account.currency, reporting, since)
            if rate_then is not None:
                effect = now["reporting_minor"] - convert(
                    now["native_minor"], account.currency, reporting, rate_then.rate_scaled
                )
        out.append(
            {
                "account_id": account.id,
                "name": account.name,
                "currency": account.currency,
                "native_minor": now["native_minor"],
                "reporting_minor": now["reporting_minor"],
                "rate": now["rate"],
                "since": since,
                "fx_effect_minor": effect,
                "series": series,
            }
        )
    return sorted(out, key=lambda f: -(f["reporting_minor"] or 0))


def _positions(s: Session) -> list[dict]:
    names = {a.id: a.name for a in s.scalars(select(Account))}
    homes = {a.id: a.currency for a in s.scalars(select(Account))}
    quoted = {
        row.ticker: row.currency
        for row in s.execute(
            select(SecurityPrice.ticker, SecurityPrice.currency).order_by(SecurityPrice.as_of)
        )
    }
    return [
        {
            "id": p.id,
            "account_id": p.account_id,
            "account_name": names.get(p.account_id, ""),
            "ticker": p.ticker,
            "kind": p.kind,
            "currency": quoted.get(p.ticker, homes.get(p.account_id, "USD")),
            "as_of": p.as_of,
            "shares": _signed_text(p.shares_micro, SHARE_SCALE),
            "price": None if p.price_scaled is None else _text(p.price_scaled, SHARE_SCALE),
            "grant_date": p.grant_date,
            "grant_price": (
                None if p.grant_price_scaled is None else _text(p.grant_price_scaled, SHARE_SCALE)
            ),
        }
        for p in s.scalars(select(Position).order_by(Position.ticker, Position.as_of))
    ]


def _summary(holdings: list[dict], foreign: list[dict]) -> dict:
    """What the page leads with, in pounds. `complete` is False when some figure had no rate."""
    owned = [h["value_reporting_minor"] for h in holdings]
    unvested = [h["unvested_value_reporting_minor"] for h in holdings if h["unvested_value_minor"]]
    cash = [f["reporting_minor"] for f in foreign]
    everything = [*owned, *unvested, *cash]
    by_account: dict[int, list[int | None]] = {}
    for h in holdings:
        by_account.setdefault(h["account_id"], []).append(h["value_reporting_minor"])
    return {
        "owned_reporting_minor": sum(v for v in owned if v is not None),
        "unvested_reporting_minor": sum(v for v in unvested if v is not None),
        "foreign_reporting_minor": sum(v for v in cash if v is not None),
        "complete": all(v is not None for v in everything),
        # What each account holds (vested, in pounds), for its own page.
        "owned_by_account": [
            {
                "account_id": account_id,
                "owned_reporting_minor": sum(v for v in values if v is not None),
                "complete": all(v is not None for v in values),
            }
            for account_id, values in sorted(by_account.items())
        ],
    }


def build(s: Session, today: date, days: int, reporting: str = "GBP") -> dict:
    """Holdings and foreign cash, each also in `reporting` (the general currency)."""
    holdings = _holdings(s, today, days, reporting)
    foreign = _foreign(s, today, days, reporting)
    return {
        "as_of": today,
        "reporting_currency": reporting,
        "summary": _summary(holdings, foreign),
        "holdings": holdings,
        "foreign": foreign,
        "positions": _positions(s),
    }
