"""Routes only the desktop app's own window can call: proved by the token the app hands to it and by
the request coming from this computer (loopback). Elsewhere (Docker, scripts/serve.sh) they do not
exist."""

import importlib
import pkgutil

from api_helpers import PASSWORD, audit_actions
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from njord.api.app import create_app
from njord.api.deps import host_only
from njord.config import Settings
from njord.db import make_engine
from njord.models import Base

TOKEN = "t" * 64
LOOPBACK = ("127.0.0.1", 50000)
HOST = {"X-Njord-Host": TOKEN}


def host_client(app, client=LOOPBACK):
    app.state.settings.host_token = TOKEN
    return TestClient(app, client=client)


def test_host_routes_do_not_exist_without_a_host_token(app):
    c = TestClient(app, client=LOOPBACK)
    assert c.get("/api/host/setup-code", headers=HOST).status_code == 404
    assert c.get("/api/host/sign-ins", headers=HOST).status_code == 404


def test_the_host_gets_the_setup_code_from_loopback_with_its_token(tmp_path):
    engine = make_engine(tmp_path / "fresh.db")
    Base.metadata.create_all(engine)
    settings = Settings(
        db_path=tmp_path / "fresh.db", allowed_hosts=["testserver"], host_token=TOKEN
    )
    app = create_app(settings=settings, engine=engine)
    with TestClient(app, client=LOOPBACK) as c:
        r = c.get("/api/host/setup-code", headers=HOST)
        assert r.status_code == 200
        assert r.json() == {"code": app.state.setup_code}
        assert app.state.setup_code
    engine.dispose()


def test_a_wrong_token_or_a_network_address_is_refused(app):
    from_lan = host_client(app, client=("192.168.1.20", 50000))
    assert from_lan.get("/api/host/sign-ins", headers=HOST).status_code == 404
    loopback = host_client(app)
    assert loopback.get("/api/host/sign-ins", headers={"X-Njord-Host": "x" * 64}).status_code == 404
    assert loopback.get("/api/host/sign-ins").status_code == 404
    assert loopback.get("/api/host/sign-ins", headers=HOST).status_code == 200


def test_the_host_lists_sign_ins_without_a_session(app):
    rows = host_client(app).get("/api/host/sign-ins", headers=HOST).json()
    assert [(r["username"], r["name"]) for r in rows] == [("alex", "Alex"), ("sam", "Sam")]
    assert all(isinstance(r["user_id"], int) for r in rows)


def test_the_host_sets_a_new_password_and_every_session_of_that_person_ends(app):
    sam = TestClient(app)
    assert (
        sam.post("/api/auth/login", json={"username": "sam", "password": PASSWORD}).status_code
        == 200
    )
    assert sam.get("/api/members").status_code == 200
    host = host_client(app)
    sam_id = next(
        r["user_id"]
        for r in host.get("/api/host/sign-ins", headers=HOST).json()
        if r["username"] == "sam"
    )
    short = host.put(
        f"/api/host/sign-ins/{sam_id}/password", headers=HOST, json={"password": "short"}
    )
    assert short.status_code == 422
    new = "a brand new long password"
    r = host.put(f"/api/host/sign-ins/{sam_id}/password", headers=HOST, json={"password": new})
    assert r.status_code == 204
    assert sam.get("/api/members").status_code == 401
    again = TestClient(app)
    assert (
        again.post("/api/auth/login", json={"username": "sam", "password": new}).status_code == 200
    )
    assert "host.password.reset" in audit_actions(app)


def test_new_passwords_from_the_host_are_rate_limited(app):
    host = host_client(app)
    url = "/api/host/sign-ins/1/password"
    for _ in range(5):
        assert host.put(url, headers=HOST, json={"password": "short"}).status_code == 422
    assert host.put(url, headers=HOST, json={"password": "short"}).status_code == 429


def test_every_host_route_is_guarded_by_host_only():
    module = importlib.import_module("njord.api.routers.host")
    routes = [r for r in module.router.routes if isinstance(r, APIRoute)]
    assert routes
    for route in routes:
        calls = {d.call for d in route.dependant.dependencies}
        assert host_only in calls, route.path


def test_the_host_router_is_part_of_the_api():
    names = {
        i.name for i in pkgutil.iter_modules(importlib.import_module("njord.api.routers").__path__)
    }
    assert "host" in names


def test_a_session_started_over_https_gets_a_secure_cookie(app):
    over_https = TestClient(app, base_url="https://localhost")
    r = over_https.post("/api/auth/login", json={"username": "alex", "password": PASSWORD})
    assert "secure" in r.headers["set-cookie"].lower()
    plain = TestClient(app)
    r = plain.post("/api/auth/login", json={"username": "alex", "password": PASSWORD})
    assert "secure" not in r.headers["set-cookie"].lower()
