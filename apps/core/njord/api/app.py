from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import Engine
from starlette.exceptions import HTTPException

from njord.accounts.service import AccountError
from njord.api.routers import (
    accounts,
    auth,
    categories,
    checkin,
    close,
    export,
    flow,
    flows,
    forecast,
    formats,
    host,
    household_settings,
    import_batches,
    imports,
    inbox,
    ledger,
    markets,
    meta,
    mortgages,
    people,
    planner,
    savings,
    search,
    setup,
    transactions,
)
from njord.config import Settings, get_settings
from njord.db import make_engine, session_scope
from njord.fx import schedule as fx_schedule
from njord.fx.fetch import Getter, http_get
from njord.imports.snapshot_csv import ImportBlocked, ImportFormatError
from njord.ledger.snapshots import FxConflict, NotFound, SnapshotConflict
from njord.markets.prices import Getter as MarketGetter
from njord.markets.prices import http_get as market_http_get
from njord.money import MoneyError
from njord.reporting.views import UnknownView
from njord.security.bodylimit import BodyLimitMiddleware
from njord.security.headers import security_headers
from njord.security.hosts import HostPolicy, TrustedHostsMiddleware
from njord.security.origin import SameOriginWritesMiddleware
from njord.security.ratelimit import LoginRateLimiter
from njord.setup import new_setup_code, setup_needed, stored_currency
from njord.sharing.pairing import PairingWindow


class SpaFiles(StaticFiles):
    """Static files with a fallback to index.html for client-side routes (never for /api)."""

    async def get_response(self, path: str, scope):
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code != 404 or path.startswith("api/") or path == "api":
                raise
            return await super().get_response("index.html", scope)


def _json(status: int):
    def handler(_request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=status)

    return handler


def create_app(
    settings: Settings | None = None,
    engine: Engine | None = None,
    fx_get: Getter = http_get,
    market_get: MarketGetter = market_http_get,
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        # While nobody can sign in, a one-time code lets the browser set Njord up. It is printed
        # here, in the server's own output, so only whoever runs the server can see it.
        with session_scope(_app.state.engine) as s:
            # The reporting currency chosen at setup outlives NJORD_REPORTING_CURRENCY.
            chosen = stored_currency(s)
            if chosen:
                _app.state.settings.reporting_currency = chosen
            if setup_needed(s):
                _app.state.setup_code = new_setup_code()
                if settings.announce_setup_code:
                    print(f"Not set up yet. Setup code: {_app.state.setup_code}", flush=True)
                    print(
                        "It works once and stops when setup is done "
                        "(or create a sign-in with the create-user command).",
                        flush=True,
                    )
        with session_scope(_app.state.engine) as s:
            automatic = fx_schedule.automatic_fetching(s, settings.fx_auto_fetch)
        if automatic:
            _app.state.auto_fetch.start()
        try:
            yield
        finally:
            _app.state.auto_fetch.stop()
            if engine is None:  # the app made its own engine: close its connections
                _app.state.engine.dispose()

    app = FastAPI(title="Njord", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine or make_engine(settings.db_path)
    app.state.fx_get = fx_get
    app.state.market_get = market_get
    app.state.limiter = LoginRateLimiter(max_attempts=5, window_seconds=300)
    app.state.ip_limiter = LoginRateLimiter(max_attempts=30, window_seconds=300)
    app.state.setup_code = None  # set at start while nobody can sign in (see njord.setup)
    app.state.setup_limiter = LoginRateLimiter(max_attempts=5, window_seconds=300)
    app.state.host_limiter = LoginRateLimiter(max_attempts=5, window_seconds=300)
    app.state.pairing_limiter = LoginRateLimiter(max_attempts=5, window_seconds=300)
    app.state.pairing_window = PairingWindow()

    # Middleware added last is outermost: headers wrap everything, including a refused Host.
    app.add_middleware(
        BodyLimitMiddleware,
        max_json_bytes=settings.max_json_bytes,
        max_upload_bytes=settings.max_upload_bytes,
    )
    # One live list for both checks: sharing at home adds this computer's address while it is on.
    # The background refresh of rates and prices: started at start-up when the household (or the
    # server's setting) wants it, and by the Settings switch at any time.
    app.state.auto_fetch = fx_schedule.AutoFetch(
        app.state.engine,
        lambda: app.state.settings.reporting_currency,
        settings.fx_refresh_hours,
        lambda url: app.state.fx_get(url),
        lambda url: app.state.market_get(url),
    )
    app.state.host_policy = HostPolicy(settings.allowed_hosts)
    app.state.listeners = None  # the desktop app attaches Listeners (njord/sharing/listeners.py)
    app.add_middleware(SameOriginWritesMiddleware, policy=app.state.host_policy)
    app.add_middleware(TrustedHostsMiddleware, policy=app.state.host_policy)

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in security_headers(
            request.url.path, settings.cookie_secure, request.headers.get("host", "")
        ).items():
            response.headers[name] = value
        return response

    for exc, status in (
        (AccountError, 422),
        (MoneyError, 422),
        (ImportFormatError, 422),
        (SnapshotConflict, 409),
        (FxConflict, 409),
        (ImportBlocked, 409),
        (UnknownView, 404),
        (NotFound, 404),
    ):
        app.add_exception_handler(exc, _json(status))

    @app.exception_handler(OverflowError)
    async def out_of_range(_request: Request, _exc: OverflowError) -> JSONResponse:
        # A date or number too large for the calculation behind it is the caller's mistake.
        return JSONResponse({"detail": "a date or number is out of range"}, status_code=422)

    @app.exception_handler(ValueError)
    async def bad_value(_request: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=422)

    for module in (
        meta,
        auth,
        accounts,
        ledger,
        imports,
        import_batches,
        inbox,
        export,
        mortgages,
        people,
        flow,
        flows,
        forecast,
        formats,
        checkin,
        planner,
        savings,
        transactions,
        categories,
        markets,
        close,
        search,
        household_settings,
        host,
        setup,
    ):
        app.include_router(module.router, prefix="/api")
    if settings.static_dir is not None:
        app.mount("/", SpaFiles(directory=settings.static_dir, html=True), name="dashboard")
    return app
