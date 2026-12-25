"""Fetch rates when the server starts and again every few hours while it runs."""

import logging
import threading
from collections.abc import Callable
from datetime import date

from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from njord.db import session_scope
from njord.fx.fetch import Getter, Refresh, http_get, refresh
from njord.markets import service as markets
from njord.markets.prices import Getter as MarketGetter
from njord.markets.prices import http_get as market_http_get
from njord.setup import stored_currency

log = logging.getLogger("njord.fx")


ATTEMPTS = 3


def _phase[T](engine: Engine, work: Callable[[Session], T]) -> T:
    """Run one step in its own session, again if SQLite refuses its late write.

    A step reads, waits for the network, then writes. If the owner saved something in between,
    SQLite refuses that write at once ("database is locked"): nothing was kept, so the step is
    simply repeated on a fresh snapshot.
    """
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with session_scope(engine) as s:
                return work(s)
        except OperationalError:
            if attempt == ATTEMPTS:
                raise
            log.info("the database was busy; trying again (%d of %d)", attempt, ATTEMPTS)
    raise AssertionError("unreachable")


def run_once(
    engine: Engine,
    reporting: str,
    get: Getter = http_get,
    market_get: MarketGetter = market_http_get,
) -> Refresh:
    # Prices first (they say which currencies the shares are quoted in), then the rates those
    # need, then the values that use both.
    # The general currency chosen in Settings outlives the one the server or the CLI started with.
    reporting = _phase(engine, lambda s: stored_currency(s)) or reporting
    prices = _phase(engine, lambda s: markets.refresh(s, date.today(), market_get, value=False))
    result = _phase(engine, lambda s: refresh(s, date.today(), get, reporting))
    prices.errors.extend(_phase(engine, lambda s: markets.revalue_all(s, date.today())))
    # Counts only: a problem line names a currency pair or a ticker, which says what is held.
    log.info("exchange rates: %d added, %d problems", result.added, len(result.errors))
    log.info("share prices: %d added, %d problems", prices.prices, len(prices.errors))
    return result


def start(
    engine: Engine,
    reporting: str,
    every_hours: int,
    get: Getter = http_get,
    market_get: MarketGetter = market_http_get,
) -> Callable[[], None]:
    """Run in a background thread. The returned function stops it."""
    stop = threading.Event()

    def loop() -> None:
        while not stop.is_set():
            try:
                run_once(engine, reporting, get, market_get)
            except Exception as exc:  # a failed refresh must never take the server down
                # The type only: a traceback could carry values from the database.
                log.error("exchange rate refresh failed (%s)", type(exc).__name__)
            stop.wait(every_hours * 3600)

    thread = threading.Thread(target=loop, name="njord-fx", daemon=True)
    thread.start()
    return stop.set


FETCH_KEY = "fetching.automatic"


def automatic_fetching(s: Session, default: bool) -> bool:
    """The household's choice in Settings, or the server's setting until someone chooses."""
    from njord.models import AppMeta

    row = s.get(AppMeta, FETCH_KEY)
    return default if row is None else row.value == "1"


def set_automatic_fetching(s: Session, on: bool) -> None:
    from njord.models import AppMeta

    s.merge(AppMeta(key=FETCH_KEY, value="1" if on else "0"))
    s.flush()


class AutoFetch:
    """Starts and stops the background refresh at any time (the Settings switch), not only at
    start-up."""

    def __init__(
        self,
        engine: Engine,
        reporting: Callable[[], str],
        every_hours: int,
        get: Getter,
        market_get: MarketGetter,
    ) -> None:
        self._engine, self._reporting, self._every = engine, reporting, every_hours
        self._get, self._market_get = get, market_get
        self._stop: Callable[[], None] | None = None

    @property
    def running(self) -> bool:
        return self._stop is not None

    def start(self) -> None:
        if self._stop is None:
            self._stop = start(
                self._engine, self._reporting(), self._every, self._get, self._market_get
            )

    def stop(self) -> None:
        if self._stop is not None:
            self._stop()
            self._stop = None
