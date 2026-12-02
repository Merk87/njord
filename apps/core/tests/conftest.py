from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from njord.db import make_engine


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    from njord.models import Base

    eng = make_engine(tmp_path / "test.db")
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    s = Session(engine, expire_on_commit=False)
    yield s
    s.close()


@pytest.fixture
def app(tmp_path):
    from api_helpers import PASSWORD

    from njord.accounts.service import create_member
    from njord.api.app import create_app
    from njord.config import Settings
    from njord.db import session_scope
    from njord.models import Base, User
    from njord.security.passwords import hash_password

    engine = make_engine(tmp_path / "api.db")
    Base.metadata.create_all(engine)
    with session_scope(engine) as s:
        for name in ("Alex", "Sam"):
            member = create_member(s, name)
            s.add(
                User(
                    username=name.lower(),
                    password_hash=hash_password(PASSWORD),
                    member_id=member.id,
                )
            )
    settings = Settings(db_path=tmp_path / "api.db", allowed_hosts=["testserver", "localhost"])
    application = create_app(settings=settings, engine=engine)
    # Nothing in the tests may reach the network: rates come back empty and prices fail loudly.
    from njord.markets.prices import MarketError

    def no_prices(url):
        raise MarketError("offline in tests")

    application.state.fx_get = lambda url: '{"rates": {}}'
    application.state.market_get = no_prices
    return application


@pytest.fixture
def anon(app):
    from fastapi.testclient import TestClient

    return TestClient(app)


@pytest.fixture
def client(app):
    from api_helpers import PASSWORD
    from fastapi.testclient import TestClient

    c = TestClient(app)
    r = c.post("/api/auth/login", json={"username": "alex", "password": PASSWORD})
    assert r.status_code == 200
    c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    return c
