"""Regression tests for the security audit: every fix has a test here."""

import importlib
import logging
import pkgutil
import sqlite3
import urllib.error
import urllib.request
import zlib
from datetime import datetime, timedelta

import pytest
from api_helpers import PASSWORD
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from njord.api.app import create_app
from njord.api.deps import auth, csrf_protected, host_only
from njord.config import Settings
from njord.db import make_engine, session_scope
from njord.models import Base, SessionToken, User
from njord.security.ratelimit import LoginRateLimiter, RateLimited

PUBLIC = {
    ("GET", "/api/meta/health"),
    ("POST", "/api/auth/login"),
    # First run, guarded by the one-time setup code and closed once a sign-in exists (test_setup).
    ("GET", "/api/setup"),
    ("POST", "/api/setup"),
    ("POST", "/api/setup/check"),
}
# The desktop app's own window: no session, its token from loopback instead (test_host).
HOST_ONLY_PREFIX = "/api/host/"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _calls(dependant):
    found = {dependant.call}
    for sub in dependant.dependencies:
        found |= _calls(sub)
    return found


# --- authorisation and CSRF coverage of every route ------------------------------------------


def _api_routes():
    package = importlib.import_module("njord.api.routers")
    for info in pkgutil.iter_modules(package.__path__):
        module = importlib.import_module(f"njord.api.routers.{info.name}")
        router = getattr(module, "router", None)
        if router is not None:
            yield from (r for r in router.routes if isinstance(r, APIRoute))


def test_every_api_route_requires_a_session_and_every_write_requires_csrf():
    seen = 0
    for route in _api_routes():
        calls = _calls(route.dependant)
        for method in route.methods - {"HEAD", "OPTIONS"}:
            seen += 1
            path = "/api" + route.path
            where = f"{method} {path}"
            if (method, path) in PUBLIC:
                continue
            if path.startswith(HOST_ONLY_PREFIX):
                assert host_only in calls, f"{where} is not host-only"
                continue
            assert auth in calls or csrf_protected in calls, f"{where} has no auth"
            if method not in SAFE_METHODS:
                assert csrf_protected in calls, f"{where} changes state without CSRF"
    assert seen > 60  # the walk really covered the API


def test_the_package_preview_needs_a_csrf_token(client):
    body = {"total": "100", "first_vest": "2027-01-01", "every_months": 12, "blocks": 2}
    assert client.post("/api/markets/packages/preview", json=body).status_code == 200
    token = client.headers.pop("X-CSRF-Token")
    assert client.post("/api/markets/packages/preview", json=body).status_code == 403
    client.headers["X-CSRF-Token"] = token


def test_openapi_and_docs_are_not_exposed(anon):
    for path in ("/openapi.json", "/docs", "/redoc", "/api/openapi.json", "/api/docs"):
        assert anon.get(path).status_code in (404, 401), path


def test_cross_origin_requests_get_no_cors_permission(client):
    r = client.get("/api/accounts", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers
    pre = client.options(
        "/api/accounts",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in pre.headers


# --- sessions ---------------------------------------------------------------------------------


def _sessions(app):
    with session_scope(app.state.engine) as s:
        return list(s.scalars(select(SessionToken)))


def test_logging_in_again_retires_the_session_the_browser_presented(app):
    c = TestClient(app)
    c.post("/api/auth/login", json={"username": "alex", "password": PASSWORD})
    old = c.cookies.get("njord_session")
    c.post("/api/auth/login", json={"username": "alex", "password": PASSWORD})
    assert c.cookies.get("njord_session") != old
    fixed = TestClient(app, cookies={"njord_session": old})
    assert fixed.get("/api/auth/me").status_code == 401
    assert len(_sessions(app)) == 1


def test_expired_sessions_are_purged_at_login_and_the_count_per_user_is_capped(app):
    with session_scope(app.state.engine) as s:
        user = s.scalar(select(User).where(User.username == "alex"))
        long_ago = datetime(2020, 1, 1)
        s.add(
            SessionToken(
                user_id=user.id,
                token_hash="0" * 64,
                csrf_token="x",
                expires_at=long_ago + timedelta(hours=12),
                created_at=long_ago,
            )
        )
    for _ in range(14):
        TestClient(app).post("/api/auth/login", json={"username": "alex", "password": PASSWORD})
    rows = _sessions(app)
    assert "0" * 64 not in {r.token_hash for r in rows}
    assert len(rows) == 10


def test_the_cookie_is_scoped_to_the_api_and_marked_secure_when_configured(tmp_path):
    engine = make_engine(tmp_path / "c.db")
    Base.metadata.create_all(engine)
    from njord.accounts.service import create_member
    from njord.security.passwords import hash_password

    with session_scope(engine) as s:
        member = create_member(s, "Alex")
        s.add(User(username="alex", password_hash=hash_password(PASSWORD), member_id=member.id))
    settings = Settings(db_path=tmp_path / "c.db", allowed_hosts=["testserver"], cookie_secure=True)
    c = TestClient(create_app(settings=settings, engine=engine))
    r = c.post("/api/auth/login", json={"username": "alex", "password": PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    for flag in ("httponly", "secure", "samesite=strict", "path=/api"):
        assert flag in cookie
    assert "strict-transport-security" in r.headers


# --- rate limiting ----------------------------------------------------------------------------


def test_one_address_cannot_dodge_the_limit_by_trying_many_usernames(anon):
    codes = [
        anon.post("/api/auth/login", json={"username": f"user{i}", "password": "bad"}).status_code
        for i in range(40)
    ]
    assert 429 in codes
    assert codes.index(429) <= 30


def test_the_limiter_forgets_idle_keys_so_it_cannot_be_used_to_fill_memory():
    clock = {"t": 0.0}
    limiter = LoginRateLimiter(max_attempts=5, window_seconds=10, clock=lambda: clock["t"])
    for i in range(1000):
        limiter.check(f"key{i}")
    clock["t"] = 11
    limiter.check("fresh")
    assert len(limiter._attempts) <= 2
    capped = LoginRateLimiter(max_attempts=5, window_seconds=1000, max_keys=50)
    for i in range(500):
        try:
            capped.check(f"k{i}")
        except RateLimited:
            pass
    assert len(capped._attempts) <= 50


# --- headers ----------------------------------------------------------------------------------


def test_security_headers_cover_framing_plugins_and_powerful_features(client):
    r = client.get("/api/accounts")
    csp = r.headers["content-security-policy"]
    for directive in ("default-src 'self'", "object-src 'none'", "frame-ancestors 'none'"):
        assert directive in csp
    assert "script-src" not in csp or "unsafe-inline" not in csp.split("script-src")[1][:60]
    assert "camera=()" in r.headers["permissions-policy"]
    assert r.headers["cross-origin-opener-policy"] == "same-origin"
    assert r.headers["cross-origin-resource-policy"] == "same-origin"
    assert "strict-transport-security" not in r.headers  # plain http in development


def test_a_request_with_a_foreign_host_header_is_refused_and_still_carries_headers(anon):
    r = anon.get("/api/meta/health", headers={"Host": "evil.example"})
    assert r.status_code == 400
    assert r.headers["x-content-type-options"] == "nosniff"


# --- request size -----------------------------------------------------------------------------


@pytest.fixture
def small_limits(tmp_path):
    from njord.accounts.service import create_member
    from njord.security.passwords import hash_password

    engine = make_engine(tmp_path / "l.db")
    Base.metadata.create_all(engine)
    with session_scope(engine) as s:
        member = create_member(s, "Alex")
        s.add(User(username="alex", password_hash=hash_password(PASSWORD), member_id=member.id))
    settings = Settings(
        db_path=tmp_path / "l.db",
        allowed_hosts=["testserver"],
        max_upload_bytes=5_000,
        max_json_bytes=500,
    )
    c = TestClient(create_app(settings=settings, engine=engine))
    r = c.post("/api/auth/login", json={"username": "alex", "password": PASSWORD})
    c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    return c


def test_an_oversized_json_body_is_refused_before_it_is_read(small_limits):
    r = small_limits.post("/api/institutions", json={"name": "x" * 2_000})
    assert r.status_code == 413


def test_an_oversized_upload_is_refused_by_declared_length_and_when_streamed(small_limits):
    big = b"a,b\n" * 5_000
    r = small_limits.post(
        "/api/imports/snapshots/preview", files={"file": ("x.csv", big, "text/csv")}
    )
    assert r.status_code == 413

    def chunks():
        for _ in range(100):
            yield b"x" * 1_000

    streamed = small_limits.post(
        "/api/imports/snapshots/preview",
        content=chunks(),
        headers={"Content-Type": "multipart/form-data; boundary=b"},
    )
    assert streamed.status_code in (400, 413)


def test_a_normal_small_request_still_works(small_limits):
    assert small_limits.post("/api/institutions", json={"name": "Bank"}).status_code == 201


# --- outbound network calls -------------------------------------------------------------------


class _Resp:
    def __init__(self, body: bytes, headers=None):
        self._body, self.headers = body, headers or {}

    def read(self, n=-1):
        out, self._body = self._body[:n], self._body[n:]
        return out

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _Opener:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.requests = response, error, []

    def open(self, request, timeout=None):
        self.requests.append((request, timeout))
        if self.error:
            raise self.error
        return self.response


PREFIX = "https://rates.example/v1/"


def _fetch(url, opener, **kw):
    from njord import outbound

    return outbound.fetch_text(url, prefix=PREFIX, max_bytes=100, timeout=3, opener=opener, **kw)


def test_outbound_refuses_other_hosts_schemes_and_lookalikes():
    from njord.outbound import FetchError

    opener = _Opener(_Resp(b"{}"))
    for url in (
        "http://rates.example/v1/x",
        "https://rates.example.evil.test/v1/x",
        "https://rates.example" + "@evil.test/v1/x",
        "https://evil.test/https://rates.example/v1/",
        "file:///etc/passwd",
        "https://rates.example/v2/x",
    ):
        with pytest.raises(FetchError):
            _fetch(url, opener)
    assert opener.requests == []


def test_outbound_reads_a_capped_body_with_a_timeout():
    from njord.outbound import FetchError

    opener = _Opener(_Resp(b'{"ok": 1}'))
    assert _fetch(PREFIX + "x", opener) == '{"ok": 1}'
    assert opener.requests[0][1] == 3
    with pytest.raises(FetchError, match="too much"):
        _fetch(PREFIX + "x", _Opener(_Resp(b"a" * 101)))
    with pytest.raises(FetchError, match="too much"):
        _fetch(PREFIX + "x", _Opener(_Resp(b"a", {"Content-Length": "999999"})))


def test_outbound_turns_network_errors_and_redirects_into_a_plain_failure():
    from njord.outbound import FetchError, _NoRedirect

    for error in (OSError("boom"), urllib.error.URLError("down"), TimeoutError()):
        with pytest.raises(FetchError):
            _fetch(PREFIX + "x", _Opener(error=error))
    # A redirect is never followed: the handler declines, so urllib raises HTTPError.
    declined = _NoRedirect().redirect_request(
        urllib.request.Request(PREFIX + "x"), None, 302, "Found", {}, "https://evil.test/"
    )
    assert declined is None


def test_outbound_stops_a_server_that_drips_data_forever():
    from njord import outbound
    from njord.outbound import FetchError

    class Slow(_Resp):
        def read(self, n=-1):
            clock["t"] += 10
            return b"x"

    clock = {"t": 0.0}
    with pytest.raises(FetchError, match="too long"):
        outbound.fetch_text(
            PREFIX + "x",
            prefix=PREFIX,
            max_bytes=10_000,
            timeout=3,
            total_timeout=20,
            opener=_Opener(Slow(b"")),
            clock=lambda: clock["t"],
        )


def test_the_real_fetchers_use_the_shared_guard_and_pinned_hosts():
    from njord.fx.fetch import FxFetchError
    from njord.fx.fetch import http_get as fx_get
    from njord.markets.prices import MarketError
    from njord.markets.prices import http_get as price_get

    with pytest.raises(FxFetchError):
        fx_get("https://evil.example/v1/2026-01-01..2026-01-02")
    with pytest.raises(FxFetchError):
        fx_get("http://api.frankfurter.dev/v1/latest")
    with pytest.raises(MarketError):
        price_get("https://query1.finance.yahoo.com.evil.test/v8/finance/chart/X")
    with pytest.raises(MarketError):
        price_get("http://query1.finance.yahoo.com/v8/finance/chart/X")


def test_a_hostile_ticker_cannot_reach_the_url():
    from datetime import date

    from njord.markets.prices import MarketError, fetch_range

    seen = []
    for ticker in ("../../etc", "A/B", "A?x=1", "a b", "", "A" * 40):
        with pytest.raises(MarketError):
            fetch_range(seen.append, ticker, date(2026, 1, 1), date(2026, 1, 2))
    assert seen == []


# --- logs and errors --------------------------------------------------------------------------


def test_database_errors_do_not_echo_the_values_that_caused_them(tmp_path):
    engine = make_engine(tmp_path / "p.db")
    with engine.begin() as conn:
        conn.execute(text("create table t (n integer primary key)"))
        conn.execute(text("insert into t values (424242)"))
    with pytest.raises(Exception) as caught:
        with engine.begin() as conn:
            conn.execute(text("insert into t values (:n)"), {"n": 424242})
    assert "424242" not in str(caught.value)


def test_the_background_refresh_logs_counts_only(caplog, tmp_path):
    from njord.fx import schedule
    from njord.markets.prices import MarketError

    engine = make_engine(tmp_path / "s.db")
    Base.metadata.create_all(engine)
    from datetime import date

    from njord.accounts.service import create_account, create_institution, create_member
    from njord.models import Position

    with session_scope(engine) as s:
        member = create_member(s, "Alex")
        inst = create_institution(s, "Broker")
        acct = create_account(
            s,
            institution_id=inst.id,
            name="Shares",
            type="investment",
            currency="GBP",
            owners={member.id: 10000},
        )
        s.add(
            Position(account_id=acct.id, ticker="SECRETCO", shares_micro=1, as_of=date(2026, 1, 1))
        )

    def boom(url):
        raise MarketError("could not reach the price service")

    caplog.set_level(logging.DEBUG)
    schedule.run_once(engine, "GBP", lambda u: '{"rates": {}}', boom)
    assert "SECRETCO" not in caplog.text


# --- SQLite and the background thread ---------------------------------------------------------


def test_the_database_waits_for_a_busy_writer_instead_of_failing_at_once(tmp_path):
    engine = make_engine(tmp_path / "w.db")
    with engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA busy_timeout").scalar() >= 10_000


def test_a_refresh_never_holds_a_write_lock_while_it_waits_for_the_network(tmp_path):
    from datetime import date

    from njord.accounts.service import create_account, create_institution, create_member
    from njord.fx.fetch import refresh
    from njord.ledger.snapshots import add_snapshot

    path = tmp_path / "lock.db"
    engine = make_engine(path)
    Base.metadata.create_all(engine)
    locked_during_fetch = []

    def fetch(url):
        other = sqlite3.connect(str(path), timeout=0)
        try:
            other.execute("BEGIN IMMEDIATE")
            other.execute("ROLLBACK")
            locked_during_fetch.append(False)
        except sqlite3.OperationalError:
            locked_during_fetch.append(True)
        finally:
            other.close()
        start, _ = url.split("/v1/")[1].split("?")[0].split("..")
        return '{"rates": {"' + start + '": {"GBP": "0.8"}}}'

    with session_scope(engine) as s:
        member = create_member(s, "Alex")
        inst = create_institution(s, "Bank")
        acct = create_account(
            s,
            institution_id=inst.id,
            name="USD",
            type="current",
            currency="USD",
            owners={member.id: 10000},
        )
        add_snapshot(s, acct.id, date(2025, 1, 31), 1000, "manual")
    with session_scope(engine) as s:
        result = refresh(s, date(2026, 6, 1), fetch, "GBP")
        assert result.added > 0
    assert len(locked_during_fetch) > 1
    assert not any(locked_during_fetch)


# --- PDFs are untrusted input -----------------------------------------------------------------


def _pdf_with_stream(raw: bytes, filter_name: str = "/FlateDecode") -> bytes:
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Contents 4 0 R >>",
        b"<< /Length %d /Filter %s >>\nstream\n" % (len(raw), filter_name.encode())
        + raw
        + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n".encode() + b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def test_a_compression_bomb_inside_a_pdf_is_refused_without_inflating_it():
    from njord.documents.pdf_text import MAX_STREAM_BYTES, read_pages
    from njord.imports.snapshot_csv import ImportFormatError

    bomb = zlib.compress(b"0" * (MAX_STREAM_BYTES * 8), 9)
    assert len(bomb) < 100_000  # small enough to pass the upload limit
    with pytest.raises(ImportFormatError):
        read_pages(_pdf_with_stream(bomb))


def test_many_small_streams_share_one_decompression_budget():
    from njord.documents import pdf_text
    from njord.imports.snapshot_csv import ImportFormatError

    stream = zlib.compress(b"q " * (pdf_text.MAX_STREAM_BYTES // 4))
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    ]
    n = 3 + pdf_text.MAX_TOTAL_STREAM_BYTES // (pdf_text.MAX_STREAM_BYTES // 2) + 4
    contents = " ".join(f"{4 + i} 0 R" for i in range(n - 4))
    objs.append(
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Contents [{contents}] >>".encode()
    )
    for _ in range(n - 4):
        objs.append(
            b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream)
            + stream
            + b"\nendstream"
        )
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n".encode() + b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    with pytest.raises(ImportFormatError):
        pdf_text.read_pages(bytes(out))


def test_a_pdf_with_too_many_pages_stops_early_and_garbage_is_a_plain_error():
    from pdf_helpers import make_pdf

    from njord.documents.pdf_text import MAX_PAGES, read_pages
    from njord.imports.snapshot_csv import ImportFormatError

    with pytest.raises(ImportFormatError, match="too many pages"):
        read_pages(make_pdf([[(10, 10, "x")]] * (MAX_PAGES + 1)))
    for junk in (b"%PDF-1.4\n" + b"\x00" * 500, b"%PDF-" + b"(" * 5000, b"not a pdf"):
        with pytest.raises(ImportFormatError):
            read_pages(junk)


def test_the_statement_regexes_do_not_blow_up_on_hostile_lines():
    import time

    from njord.imports import mortgage_pdf

    hostile = "01 Jan 26 " + "1," * 20_000 + " 1,1.1"
    start = time.perf_counter()
    mortgage_pdf._LLOYDS_ROW.match(hostile)
    mortgage_pdf._LLOYDS_ROW.match("01 Jan 26 " + "a " * 20_000)
    assert time.perf_counter() - start < 2


# --- XSS: what the browser is told about the dashboard itself ---------------------------------


def _directives(csp: str) -> dict[str, list[str]]:
    out = {}
    for part in csp.split(";"):
        words = part.split()
        if words:
            out[words[0]] = words[1:]
    return out


def test_the_dashboard_pages_are_served_with_a_strict_content_security_policy(tmp_path):
    from test_static_serving import make_client

    c = make_client(tmp_path)
    for path in ("/", "/mortgages", "/assets/app.js", "/api/meta/health", "/api/nope"):
        csp = _directives(c.get(path).headers["content-security-policy"])
        assert csp["default-src"] == ["'self'"], path
        assert csp["script-src"] == ["'self'"], path  # no inline script, no eval, no remote origin
        assert csp["object-src"] == ["'none'"]
        assert csp["frame-ancestors"] == ["'none'"]
        assert csp["base-uri"] == ["'self'"]
        assert csp["form-action"] == ["'self'"]
        assert "'unsafe-eval'" not in " ".join(sum(csp.values(), []))
        assert "*" not in " ".join(sum(csp.values(), []))
        assert "http:" not in " ".join(sum(csp.values(), []))


def test_the_built_dashboard_has_no_inline_script_for_the_policy_to_block():
    import re
    from pathlib import Path

    index = Path(__file__).resolve().parents[2] / "dashboard" / "dist" / "index.html"
    if not index.exists():
        pytest.skip("the dashboard has not been built here")
    scripts = re.findall(r"<script\b([^>]*)>", index.read_text())
    assert scripts and all("src=" in attrs for attrs in scripts)
    assert "onclick=" not in index.read_text().lower()


def test_static_files_cannot_be_escaped_with_dot_dot_paths(tmp_path):
    from test_static_serving import make_client

    (tmp_path / "secret.txt").write_text("top secret")
    c = make_client(tmp_path)
    for path in (
        "/../secret.txt",
        "/%2e%2e/secret.txt",
        "/assets/../../secret.txt",
        "/..%2fsecret.txt",
    ):
        assert "top secret" not in c.get(path).text


def test_hsts_is_never_sent_for_localhost_so_plain_local_servers_keep_working(tmp_path):
    """Browsers remember HSTS for `localhost` for a year: http://localhost:8090 (the plain local
    server) would then be forced to HTTPS and stop opening. Network addresses still get it."""
    engine = make_engine(tmp_path / "h.db")
    Base.metadata.create_all(engine)
    settings = Settings(
        db_path=tmp_path / "h.db",
        allowed_hosts=["192.168.1.20", "localhost", "127.0.0.1"],
        cookie_secure=True,
    )
    c = TestClient(create_app(settings=settings, engine=engine))
    over_network = c.get("/api/setup", headers={"Host": "192.168.1.20"})
    assert "strict-transport-security" in over_network.headers
    for host in ("localhost", "127.0.0.1", "localhost:443"):
        r = c.get("/api/setup", headers={"Host": host})
        assert r.status_code == 200 and "strict-transport-security" not in r.headers, host
