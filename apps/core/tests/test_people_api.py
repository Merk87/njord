"""People and sign-ins from the app: any number of people, everyone signed in is equal."""

from api_helpers import PASSWORD, audit_actions, make_account
from fastapi.testclient import TestClient

NEW_PASSWORD = "another long password"


def names(client):
    return [m["name"] for m in client.get("/api/members").json()]


def test_anyone_signed_in_can_add_as_many_people_as_the_household_has(client):
    for name in ["Robin", "Kim", "Jo"]:
        r = client.post("/api/members", json={"name": f"  {name} "})
        assert r.status_code == 201 and r.json()["name"] == name
    assert names(client) == ["Alex", "Sam", "Robin", "Kim", "Jo"]


def test_a_person_can_be_renamed_but_two_people_never_share_a_name(client):
    robin = client.post("/api/members", json={"name": "Robin"}).json()
    assert (
        client.put(f"/api/members/{robin['id']}", json={"name": "Robyn"}).json()["name"] == "Robyn"
    )
    assert client.post("/api/members", json={"name": "alex"}).status_code == 422
    assert client.put(f"/api/members/{robin['id']}", json={"name": "SAM"}).status_code == 422
    assert client.post("/api/members", json={"name": "   "}).status_code == 422


def test_a_person_with_nothing_is_removed_but_one_who_owns_or_signs_in_stays(app, client):
    robin = client.post("/api/members", json={"name": "Robin"}).json()
    assert client.delete(f"/api/members/{robin['id']}").status_code == 204
    kim = client.post("/api/members", json={"name": "Kim"}).json()
    make_account(
        client, "Kim's ISA", "cash_isa", owners=[{"member_id": kim["id"], "share_bp": 10000}]
    )
    refused = client.delete(f"/api/members/{kim['id']}")
    assert refused.status_code == 409 and "owns accounts" in refused.json()["detail"]
    sam = next(m for m in client.get("/api/members").json() if m["name"] == "Sam")
    assert client.delete(f"/api/members/{sam['id']}").status_code == 409  # Sam can sign in
    assert "person.add" in audit_actions(app) and "person.remove" in audit_actions(app)


def test_sign_ins_are_listed_and_anyone_can_give_a_person_one(app, client):
    robin = client.post("/api/members", json={"name": "Robin"}).json()
    r = client.post(
        "/api/users", json={"member_id": robin["id"], "username": "robin", "password": PASSWORD}
    )
    assert r.status_code == 201 and r.json()["member_name"] == "Robin"
    listed = {u["username"]: u["member_name"] for u in client.get("/api/users").json()}
    assert listed == {"alex": "Alex", "sam": "Sam", "robin": "Robin"}
    login = TestClient(app).post(
        "/api/auth/login", json={"username": "robin", "password": PASSWORD}
    )
    assert login.status_code == 200
    assert all(
        "password" not in u and "password_hash" not in u for u in client.get("/api/users").json()
    )


def test_a_sign_in_needs_a_free_username_and_a_long_password(client):
    sam = next(m for m in client.get("/api/members").json() if m["name"] == "Sam")
    taken = {"member_id": sam["id"], "username": "ALEX", "password": PASSWORD}
    assert client.post("/api/users", json=taken).status_code == 422
    short = {"member_id": sam["id"], "username": "sam2", "password": "too short"}
    assert client.post("/api/users", json=short).status_code == 422


def test_removing_someone_elses_sign_in_ends_their_sessions_but_yours_cannot_go(app, client):
    sam_client = TestClient(app)
    sam_client.post("/api/auth/login", json={"username": "sam", "password": PASSWORD})
    assert sam_client.get("/api/auth/me").status_code == 200
    users = {u["username"]: u["id"] for u in client.get("/api/users").json()}
    assert client.delete(f"/api/users/{users['sam']}").status_code == 204
    assert sam_client.get("/api/auth/me").status_code == 401
    assert client.delete(f"/api/users/{users['alex']}").status_code == 422
    assert "sign_in.remove" in audit_actions(app)


def test_you_change_your_password_with_the_current_one_and_other_sessions_end(app, client):
    other = TestClient(app)
    other.post("/api/auth/login", json={"username": "alex", "password": PASSWORD})
    wrong = client.put("/api/auth/password", json={"current": "not it at all", "new": NEW_PASSWORD})
    assert wrong.status_code == 403
    r = client.put("/api/auth/password", json={"current": PASSWORD, "new": NEW_PASSWORD})
    assert r.status_code == 204
    assert client.get("/api/auth/me").status_code == 200  # this session stays
    assert other.get("/api/auth/me").status_code == 401  # the others end
    fresh = TestClient(app)
    old = fresh.post("/api/auth/login", json={"username": "alex", "password": PASSWORD})
    assert old.status_code == 401
    new = fresh.post("/api/auth/login", json={"username": "alex", "password": NEW_PASSWORD})
    assert new.status_code == 200
    short = client.put("/api/auth/password", json={"current": NEW_PASSWORD, "new": "short"})
    assert short.status_code == 422
    assert "auth.password_change" in audit_actions(app)


def test_settings_lists_each_person_with_their_sign_in_and_what_they_own(client):
    robin = client.post("/api/members", json={"name": "Robin"}).json()
    make_account(
        client,
        "Joint",
        "current",
        owners=[{"member_id": 1, "share_bp": 5000}, {"member_id": 2, "share_bp": 5000}],
    )
    people = {p["name"]: p for p in client.get("/api/people").json()}
    assert people["Alex"]["sign_in"]["username"] == "alex" and people["Alex"]["accounts"] == 1
    assert people["Sam"]["accounts"] == 1
    assert people["Robin"] == {
        "id": robin["id"],
        "name": "Robin",
        "sign_in": None,
        "accounts": 0,
        "flows": 0,
    }


def test_anyone_can_give_another_person_a_new_password_which_ends_their_sessions(app, client):
    sam_client = TestClient(app)
    sam_client.post("/api/auth/login", json={"username": "sam", "password": PASSWORD})
    users = {u["username"]: u["id"] for u in client.get("/api/users").json()}
    r = client.put(f"/api/users/{users['sam']}/password", json={"new": NEW_PASSWORD})
    assert r.status_code == 204
    assert sam_client.get("/api/auth/me").status_code == 401
    login = TestClient(app).post(
        "/api/auth/login", json={"username": "sam", "password": NEW_PASSWORD}
    )
    assert login.status_code == 200
    # Your own goes through Sign-in and security, with the current one.
    assert (
        client.put(f"/api/users/{users['alex']}/password", json={"new": NEW_PASSWORD}).status_code
        == 422
    )
    assert "sign_in.password_set" in audit_actions(app)


def test_a_new_password_must_differ_from_the_current_one(client):
    r = client.put("/api/auth/password", json={"current": PASSWORD, "new": PASSWORD})
    assert r.status_code == 422
