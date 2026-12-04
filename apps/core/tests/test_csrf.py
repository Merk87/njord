"""CSRF: every state-changing route is protected, proved route by route.

The route list is read from the routers themselves, so a new route that changes state without the
`csrf_protected` dependency fails the first test, and one without a working token check fails the
parametrised ones, with no test to update.
"""

import importlib
import logging
import pkgutil
import re

import pytest
from api_helpers import PASSWORD
from fastapi import params
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from njord.api.deps import auth, csrf_protected, host_only
from njord.db import session_scope
from njord.models import Base

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
LOGIN = ("POST", "/api/auth/login")
# First run: nobody can sign in yet, so setup is guarded by its one-time code instead (test_setup).
SETUP = {("POST", "/api/setup"), ("POST", "/api/setup/check")}
NO_SESSION_WRITES = {LOGIN, *SETUP}
# The desktop app's own window: guarded by its token and loopback instead (test_host checks every
# route under this prefix depends on host_only).
HOST_PREFIX = "/api/host/"


def _calls(dependant):
    found = {dependant.call}
    for sub in dependant.dependencies:
        found |= _calls(sub)
    return found


def api_routes():
    package = importlib.import_module("njord.api.routers")
    for info in pkgutil.iter_modules(package.__path__):
        module = importlib.import_module(f"njord.api.routers.{info.name}")
        router = getattr(module, "router", None)
        if router is not None:
            yield from (r for r in router.routes if isinstance(r, APIRoute))


def write_routes():
    out = []
    for route in api_routes():
        for method in sorted(route.methods & UNSAFE):
            path = "/api" + route.path
            if (method, path) not in NO_SESSION_WRITES and not path.startswith(HOST_PREFIX):
                out.append((method, "/api" + route.path, route))
    return out


def is_multipart(route) -> bool:
    return any(
        isinstance(p.field_info, params.File | params.Form) for p in route.dependant.body_params
    )


def concrete(path: str) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: "2026-11" if m.group(1) == "period" else "1", path)


WRITES = write_routes()
IDS = [f"{m} {p}" for m, p, _ in WRITES]


def send(client, method, path, route, headers=None):
    kw = {"headers": headers or {}}
    if is_multipart(route):
        kw["files"] = {
            "file": ("x.csv", b"a,b\n", "text/csv"),
            "files": ("x.csv", b"a", "text/csv"),
        }
    else:
        kw["json"] = {}
    return client.request(method, concrete(path), **kw)


def test_the_walk_found_the_whole_api():
    assert len(WRITES) >= 40


def test_every_state_changing_route_depends_on_csrf_protected():
    missing = [
        f"{m} {p}" for m, p, route in WRITES if csrf_protected not in _calls(route.dependant)
    ]
    assert missing == [], f"state-changing routes without CSRF protection: {missing}"


def test_get_routes_never_depend_on_a_write_and_the_only_public_ones_are_known():
    public = []
    for route in api_routes():
        calls = _calls(route.dependant)
        guarded = auth in calls or csrf_protected in calls or host_only in calls
        if "GET" in route.methods and not guarded:
            public.append("/api" + route.path)
    assert sorted(public) == ["/api/meta/health", "/api/setup"]  # setup says only yes or no


@pytest.mark.parametrize(("method", "path", "route"), WRITES, ids=IDS)
def test_a_write_without_the_token_is_refused_with_403(client, method, path, route):
    client.headers.pop("X-CSRF-Token", None)
    assert send(client, method, path, route).status_code == 403


@pytest.mark.parametrize(("method", "path", "route"), WRITES, ids=IDS)
def test_a_write_with_a_wrong_token_is_refused_with_403(client, method, path, route):
    r = send(client, method, path, route, headers={"X-CSRF-Token": "not-the-token"})
    assert r.status_code == 403


@pytest.mark.parametrize(("method", "path", "route"), WRITES, ids=IDS)
def test_a_write_without_a_session_is_refused_with_401(anon, method, path, route):
    assert send(anon, method, path, route).status_code == 401


@pytest.mark.parametrize(("method", "path", "route"), WRITES, ids=IDS)
def test_with_the_right_token_the_csrf_check_passes(client, method, path, route):
    # Whatever the route then says (404, 409, 422...), it is not the CSRF check refusing.
    assert send(client, method, path, route).status_code not in (401, 403)


def test_a_token_from_another_session_is_refused(app, client):
    other = TestClient(app)
    token = other.post("/api/auth/login", json={"username": "sam", "password": PASSWORD}).json()[
        "csrf_token"
    ]
    r = client.post("/api/institutions", json={"name": "A"}, headers={"X-CSRF-Token": token})
    assert r.status_code == 403


def test_the_token_is_compared_in_constant_time():
    import inspect

    from njord.api import deps

    assert "compare_digest" in inspect.getsource(deps.csrf_protected)


# --- GET never changes state -----------------------------------------------------------------


def test_no_get_route_changes_the_database_except_the_audit_note_of_an_export(app, client):
    from njord.seed import SeedRefused, seed_demo

    try:
        with session_scope(app.state.engine) as s:
            seed_demo(s)
    except SeedRefused:
        pass

    def counts():
        with session_scope(app.state.engine) as s:
            return {
                t: s.execute(text(f'select count(*) from "{t}"')).scalar()
                for t in Base.metadata.tables
                if t not in {"audit_event"}
            }

    before = counts()
    for route in api_routes():
        if "GET" in route.methods:
            client.get(concrete("/api" + route.path))
    assert counts() == before
    with session_scope(app.state.engine) as s:
        from njord.models import AuditEvent

        actions = {e.action for e in s.scalars(select(AuditEvent))}
    assert {a for a in actions if a.startswith("export.")} <= {"export.json", "export.csv"}


# --- login CSRF, cookie, leakage -------------------------------------------------------------


def test_a_login_from_another_site_is_refused_even_with_correct_credentials(anon):
    r = anon.post(
        "/api/auth/login",
        json={"username": "alex", "password": PASSWORD},
        headers={"Origin": "https://evil.example"},
    )
    assert r.status_code == 403
    assert "set-cookie" not in r.headers
    assert anon.get("/api/auth/me").status_code == 401


def test_a_login_cannot_be_sent_as_a_plain_form_or_text_post(anon):
    # The classic login-CSRF vector: an auto-submitted form (urlencoded or text/plain).
    form = anon.post("/api/auth/login", data={"username": "alex", "password": PASSWORD})
    plain = anon.post(
        "/api/auth/login",
        content=f'{{"username":"alex","password":"{PASSWORD}"}}',
        headers={"Content-Type": "text/plain"},
    )
    for r in (form, plain):
        assert r.status_code in (415, 422)
        assert "set-cookie" not in r.headers


@pytest.mark.parametrize("origin", ["https://evil.example", "null", "http://localhost.evil.test"])
def test_writes_with_a_foreign_origin_are_refused_before_the_token_is_even_checked(client, origin):
    r = client.post("/api/institutions", json={"name": "A"}, headers={"Origin": origin})
    assert r.status_code == 403
    assert client.get("/api/institutions").json() == []


def test_a_write_from_the_dashboards_own_origin_works(client):
    r = client.post("/api/institutions", json={"name": "A"}, headers={"Origin": "http://localhost"})
    assert r.status_code == 201


def test_the_session_cookie_cannot_be_read_by_scripts_or_sent_cross_site(anon):
    r = anon.post("/api/auth/login", json={"username": "alex", "password": PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/api" in cookie
    assert r.json()["csrf_token"] not in cookie  # the token is never in the cookie


def test_the_csrf_token_never_appears_in_urls_logs_or_audit_details(app, client, caplog):
    caplog.set_level(logging.DEBUG)
    token = client.headers["X-CSRF-Token"]
    client.post("/api/institutions", json={"name": "A"})
    client.get("/api/accounts")
    assert token not in caplog.text
    from njord.models import AuditEvent

    with session_scope(app.state.engine) as s:
        assert all(token not in e.detail_json for e in s.scalars(select(AuditEvent)))
    # It is only ever handed out in the body of a sign-in or /auth/me answer.
    for path in ("/api/accounts", "/api/meta", "/api/members"):
        r = client.get(path)
        assert token not in r.text and token not in str(r.headers)
    assert token in client.get("/api/auth/me").text
