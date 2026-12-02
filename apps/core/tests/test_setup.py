"""First run: while no sign-in exists, a one-time setup code lets the browser create the household."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from njord.api.app import create_app
from njord.config import Settings
from njord.db import make_engine
from njord.models import Base

CODE = "7KQ4-M2XP"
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
    r = setup(c, code="AAAA-BBBB")
    assert r.status_code == 403
    assert c.get("/api/setup").json() == {"needed": True}


def test_the_code_can_be_typed_loosely(fresh):
    assert setup(TestClient(fresh), code=" 7kq4m2xp ").status_code == 200


def test_guessing_the_code_is_slowed_down(fresh):
    c = TestClient(fresh)
    codes = [setup(c, code=f"AAAA-{i:04d}").status_code for i in range(6)]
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
        {"demo": True, "people": []},
    ],
)
def test_what_cannot_make_a_household_is_refused_and_nothing_is_created(fresh, body):
    c = TestClient(fresh)
    assert setup(c, **body).status_code == 422
    assert c.get("/api/setup").json() == {"needed": True}


def test_the_code_can_be_checked_on_its_own_before_the_rest_is_filled_in(fresh):
    c = TestClient(fresh)
    assert c.post("/api/setup/check", json={"code": "7kq4m2xp"}).status_code == 204
    assert c.post("/api/setup/check", json={"code": "AAAA-BBBB"}).status_code == 403
    assert c.get("/api/setup").json() == {"needed": True}  # checking changes nothing


def test_checking_counts_towards_the_same_limit_on_guesses(fresh):
    c = TestClient(fresh)
    statuses = [
        c.post("/api/setup/check", json={"code": f"AAAA-{i:04d}"}).status_code for i in range(6)
    ]
    assert statuses[:5] == [403] * 5 and statuses[5] == 429


def test_a_few_typos_then_the_right_code_still_lets_you_finish(fresh):
    c = TestClient(fresh)
    for typo in ["7KQ4-M2XB", "7KQ4-M2X", "7KQ4-N2XP", "7KQ4M2XQ"]:
        assert c.post("/api/setup/check", json={"code": typo}).status_code == 403
    assert c.post("/api/setup/check", json={"code": CODE}).status_code == 204
    assert setup(c).status_code == 200  # the right code cleared the count, as sign-in does


def test_the_reporting_currency_is_chosen_at_setup_and_kept(fresh):
    c = TestClient(fresh)
    assert setup(c, currency="EUR").status_code == 200
    assert c.get("/api/meta").json()["reporting_currency"] == "EUR"
    # Restarted with the environment's default (GBP), it reads the choice back from the database.
    restarted = create_app(
        settings=Settings(db_path=fresh.state.settings.db_path, allowed_hosts=["testserver"]),
        engine=fresh.state.engine,
    )
    with TestClient(restarted) as again:
        again.cookies.update(c.cookies)
        assert again.get("/api/meta").json()["reporting_currency"] == "EUR"


def test_an_unknown_currency_is_refused(fresh):
    assert setup(TestClient(fresh), currency="XYZ").status_code == 422


def test_usernames_are_kept_in_lowercase_and_sign_in_ignores_case(fresh):
    c = TestClient(fresh)
    assert setup(c, username="Sam.Jones").json()["user"]["username"] == "sam.jones"
    r = TestClient(fresh).post(
        "/api/auth/login", json={"username": "SAM.JONES", "password": PASSWORD}
    )
    assert r.status_code == 200


def test_starting_the_server_makes_and_prints_a_code_only_while_nobody_can_sign_in(
    tmp_path: Path, capsys
):
    engine = make_engine(tmp_path / "start.db")
    Base.metadata.create_all(engine)
    settings = Settings(db_path=tmp_path / "start.db", allowed_hosts=["testserver"])
    app = create_app(settings=settings, engine=engine)
    with TestClient(app) as c:
        code = app.state.setup_code
        assert code and len(code.replace("-", "")) == 8
        assert code in capsys.readouterr().out
        assert setup(c, code=code).status_code == 200
        assert app.state.setup_code is None


def test_an_install_with_a_sign_in_prints_no_code(app, capsys):
    with TestClient(app):
        assert app.state.setup_code is None
    assert "setup code" not in capsys.readouterr().out
