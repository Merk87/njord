"""First run: while no sign-in exists, a one-time setup code lets the browser create the household."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from njord.api.app import create_app
from njord.config import Settings
from njord.db import make_engine
from njord.models import Base

CODE = "K7QM-2XPA-9WRT"
PASSWORD = "a long enough password"


@pytest.fixture
def fresh(tmp_path: Path):
    """An app over an empty database: nobody can sign in yet."""
    engine = make_engine(tmp_path / "fresh.db")
    Base.metadata.create_all(engine)
    settings = Settings(db_path=tmp_path / "fresh.db", allowed_hosts=["testserver"])
    app = create_app(settings=settings, engine=engine)
    app.state.setup_code = CODE
    return app


def setup(client, **body):
    payload = {
        "code": CODE,
        "people": ["Alex", "Sam", "Robin"],
        "me": 1,
        "username": "sam",
        "password": PASSWORD,
    }
    return client.post("/api/setup", json={**payload, **body})


def test_a_new_install_says_it_needs_setting_up_without_anyone_signed_in(fresh):
    assert TestClient(fresh).get("/api/setup").json() == {"needed": True}


def test_setup_creates_every_person_and_signs_you_in_as_the_one_you_picked(fresh):
    c = TestClient(fresh)
    r = setup(c)
    assert r.status_code == 200, r.text
    assert r.json()["user"]["member_name"] == "Sam" and r.json()["csrf_token"]
    me = c.get("/api/auth/me").json()["user"]
    assert me["username"] == "sam" and me["member_name"] == "Sam"
    assert [m["name"] for m in c.get("/api/members").json()] == ["Alex", "Sam", "Robin"]
    assert c.get("/api/setup").json() == {"needed": False}


def test_the_code_works_once_and_then_setup_is_closed(fresh):
    c = TestClient(fresh)
    assert setup(c).status_code == 200
    again = setup(TestClient(fresh), username="other")
    assert again.status_code == 409
    assert "sign in" in again.json()["detail"]


def test_a_wrong_code_creates_nothing(fresh):
    c = TestClient(fresh)
    r = setup(c, code="AAAA-BBBB-CCCC")
    assert r.status_code == 403
    assert c.get("/api/setup").json() == {"needed": True}


def test_the_code_can_be_typed_loosely(fresh):
    assert setup(TestClient(fresh), code=" k7qm 2xpa 9wrt ").status_code == 200


def test_guessing_the_code_is_slowed_down(fresh):
    c = TestClient(fresh)
    codes = [setup(c, code=f"AAAA-BBBB-{i:04d}").status_code for i in range(6)]
    assert codes[:5] == [403] * 5 and codes[5] == 429


@pytest.mark.parametrize(
    "body",
    [
        {"people": []},
        {"people": ["Alex", " alex "]},
        {"people": ["Alex", ""]},
        {"me": 3},
        {"me": -1},
        {"password": "too short"},
        {"username": "a"},
        {"username": "sam smith"},
    ],
)
def test_what_cannot_make_a_household_is_refused_and_nothing_is_created(fresh, body):
    c = TestClient(fresh)
    assert setup(c, **body).status_code == 422
    assert c.get("/api/setup").json() == {"needed": True}


def test_the_demo_household_can_be_chosen_instead_of_people(fresh):
    c = TestClient(fresh)
    r = setup(c, people=[], me=0, demo=True, username="demo")
    assert r.status_code == 200, r.text
    assert c.get("/api/meta").json()["is_demo"] is True
    assert r.json()["user"]["member_name"] == "Alex"
    assert len(c.get("/api/accounts").json()) > 5


def test_starting_the_server_makes_and_prints_a_code_only_while_nobody_can_sign_in(
    tmp_path: Path, capsys
):
    engine = make_engine(tmp_path / "start.db")
    Base.metadata.create_all(engine)
    settings = Settings(db_path=tmp_path / "start.db", allowed_hosts=["testserver"])
    app = create_app(settings=settings, engine=engine)
    with TestClient(app) as c:
        code = app.state.setup_code
        assert code and len(code.replace("-", "")) == 12
        assert code in capsys.readouterr().out
        assert setup(c, code=code).status_code == 200
        assert app.state.setup_code is None


def test_an_install_with_a_sign_in_prints_no_code(app, capsys):
    with TestClient(app):
        assert app.state.setup_code is None
    assert "setup code" not in capsys.readouterr().out
