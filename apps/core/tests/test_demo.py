"""The demo backend: a fresh synthetic household served without touching the network."""

from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from njord.demo import REPOSITORY, DemoRefused, demo_app, prepare_demo_db

PASSWORD = "a demo password, long enough"


def signed_in(app) -> TestClient:
    client = TestClient(app)
    # The sign-in setup would make for Alex: the name, in lower case.
    r = client.post("/api/auth/login", json={"username": "alex", "password": PASSWORD})
    assert r.status_code == 200
    return client


def test_a_fresh_database_holds_the_demo_household_and_a_demo_sign_in(tmp_path: Path):
    db = tmp_path / "demo.db"
    today = date.today()
    prepare_demo_db(db, today, PASSWORD)
    client = signed_in(demo_app(db, today))
    assert [m["name"] for m in client.get("/api/members").json()] == ["Alex", "Sam"]
    assert len(client.get("/api/accounts").json()) > 5
    overview = client.get(f"/api/reports/overview?start={today.replace(day=1)}&end={today}")
    assert overview.status_code == 200
    assert overview.json()["kpis"]["net_worth"] != 0


def test_it_never_reuses_a_database(tmp_path: Path):
    db = tmp_path / "demo.db"
    db.write_bytes(b"")
    with pytest.raises(DemoRefused, match="already exists"):
        prepare_demo_db(db, date.today(), PASSWORD)


def test_it_never_writes_inside_the_repository():
    db = REPOSITORY / "data" / "never-created-by-the-demo.db"
    with pytest.raises(DemoRefused, match="outside the repository"):
        prepare_demo_db(db, date.today(), PASSWORD)
    assert not db.exists()


def test_the_recording_day_must_be_today(tmp_path: Path):
    db = tmp_path / "demo.db"
    prepare_demo_db(db, date.today(), PASSWORD)
    with pytest.raises(DemoRefused, match="today"):
        demo_app(db, date(2000, 1, 1))


def test_markets_and_rates_never_reach_the_network(tmp_path: Path):
    from njord.api.app import http_get, market_http_get
    from njord.markets.prices import MarketError

    db = tmp_path / "demo.db"
    prepare_demo_db(db, date.today(), PASSWORD)
    app = demo_app(db, date.today())
    # The app keeps the getters it was given: they must be the demo's, never the real ones.
    assert app.state.fx_get is not http_get
    assert app.state.market_get is not market_http_get
    assert app.state.fx_get("https://rates.example/latest") == '{"rates": {}}'
    with pytest.raises(MarketError):
        app.state.market_get("https://prices.example/NJDEMO")
    client = signed_in(app)
    assert client.get("/api/markets").status_code == 200
    assert client.get("/api/fx-rates").status_code == 200
