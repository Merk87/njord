import logging

from api_helpers import PASSWORD, audit_actions, make_account


def test_health_is_public_but_everything_else_needs_a_session(anon):
    assert anon.get("/api/meta/health").status_code == 200
    for path in ("/api/accounts", "/api/members", "/api/meta", "/api/reports/overview"):
        assert anon.get(path).status_code == 401, path


def test_login_sets_a_hardened_cookie_and_me_works(anon):
    r = anon.post("/api/auth/login", json={"username": "alex", "password": PASSWORD})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "njord_session=" in cookie and "httponly" in cookie and "samesite=strict" in cookie
    me = anon.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["user"]["username"] == "alex"
    assert me.json()["csrf_token"] == r.json()["csrf_token"]


def test_bad_credentials_are_indistinguishable(anon):
    wrong = anon.post("/api/auth/login", json={"username": "alex", "password": "nope"})
    ghost = anon.post("/api/auth/login", json={"username": "ghost", "password": "nope"})
    assert wrong.status_code == ghost.status_code == 401
    assert wrong.json() == ghost.json()


def test_login_is_rate_limited(anon):
    codes = [
        anon.post("/api/auth/login", json={"username": "alex", "password": "bad"}).status_code
        for _ in range(6)
    ]
    assert codes == [401, 401, 401, 401, 401, 429]


def test_writes_require_a_matching_csrf_token(client):
    token = client.headers.pop("X-CSRF-Token")
    assert client.post("/api/institutions", json={"name": "A"}).status_code == 403
    assert (
        client.post(
            "/api/institutions", json={"name": "A"}, headers={"X-CSRF-Token": "wrong"}
        ).status_code
        == 403
    )
    ok = client.post("/api/institutions", json={"name": "A"}, headers={"X-CSRF-Token": token})
    assert ok.status_code == 201


def test_logout_invalidates_the_session(client):
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def test_responses_carry_security_headers_and_foreign_hosts_are_refused(client):
    r = client.get("/api/members")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "no-store"
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert client.get("/api/members", headers={"Host": "evil.example"}).status_code == 400


def test_login_does_not_log_the_password_or_tokens(anon, caplog):
    caplog.set_level(logging.DEBUG)
    r = anon.post("/api/auth/login", json={"username": "alex", "password": PASSWORD})
    assert PASSWORD not in caplog.text and r.json()["csrf_token"] not in caplog.text


def test_account_lifecycle_and_audit_trail(client, app):
    acc = make_account(client)
    assert acc["kind"] == "asset" and acc["owners"][0]["share_bp"] == 10000
    members = client.get("/api/members").json()
    shared = [
        {"member_id": members[0]["id"], "share_bp": 6000},
        {"member_id": members[1]["id"], "share_bp": 4000},
    ]
    assert (
        client.put(f"/api/accounts/{acc['id']}/owners", json={"owners": shared}).status_code == 200
    )
    bad = [{"member_id": members[0]["id"], "share_bp": 9999}]
    r = client.put(f"/api/accounts/{acc['id']}/owners", json={"owners": bad})
    assert r.status_code == 422 and "10000" in r.json()["detail"]
    assert (
        client.post(f"/api/accounts/{acc['id']}/close", json={"on": "2026-03-01"}).status_code
        == 200
    )
    listed = client.get("/api/accounts").json()
    assert listed[0]["status"] == "closed" and len(listed[0]["owners"]) == 2
    actions = audit_actions(app)
    for expected in (
        "auth.login",
        "institution.create",
        "account.create",
        "account.owners",
        "account.close",
    ):
        assert expected in actions


def test_snapshots_amounts_are_decimal_strings_validated_server_side(client, app):
    acc = make_account(client)
    ok = client.post(
        "/api/snapshots",
        json={"account_id": acc["id"], "as_of": "2026-01-31", "amount": "£1,234.50"},
    )
    assert ok.status_code == 201 and ok.json()["amount_minor"] == 123450
    bad = client.post(
        "/api/snapshots", json={"account_id": acc["id"], "as_of": "2026-02-28", "amount": "1.234"}
    )
    assert bad.status_code == 422 and "Traceback" not in bad.text
    conflict = client.post(
        "/api/snapshots", json={"account_id": acc["id"], "as_of": "2026-01-31", "amount": "9.99"}
    )
    assert conflict.status_code == 409
    assert client.get(f"/api/snapshots?account_id={acc['id']}").json()[0]["amount_minor"] == 123450
    assert "snapshot.create" in audit_actions(app)
    assert all("amount" not in str(e) for e in audit_actions(app))


def test_fx_rates_and_overview_end_to_end(client):
    usd = make_account(client, "Brokerage", "investment", "USD")
    gbp = make_account(client, "Current")
    client.post(
        "/api/snapshots", json={"account_id": usd["id"], "as_of": "2026-01-31", "amount": "1000.00"}
    )
    client.post(
        "/api/snapshots", json={"account_id": gbp["id"], "as_of": "2026-01-31", "amount": "500.00"}
    )
    assert (
        client.post(
            "/api/fx-rates",
            json={"as_of": "2026-01-01", "base": "USD", "quote": "GBP", "rate": "0.8"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/fx-rates",
            json={"as_of": "2026-01-01", "base": "USD", "quote": "GBP", "rate": "0.9"},
        ).status_code
        == 409
    )
    assert client.get("/api/fx-rates").json()[0]["rate"] == "0.80000000"
    r = client.get("/api/reports/overview?view=household&start=2026-01-01&end=2026-01-31")
    assert r.status_code == 200
    body = r.json()
    assert body["kpis"]["net_worth"] == 130000  # 500.00 + 1000 USD at 0.8
    assert body["series"][-1]["date"] == "2026-01-31" and body["is_demo"] is False
    assert client.get("/api/reports/overview?view=member:999").status_code == 404
    assert client.get("/api/reports/overview?start=2026-02-01&end=2026-01-01").status_code == 422


def test_meta(client):
    body = client.get("/api/meta").json()
    assert body["reporting_currency"] == "GBP" and body["is_demo"] is False and "version" in body


def _csv_file(text):
    return {"file": ("snapshots.csv", text.encode(), "text/csv")}


def test_import_preview_commit_and_idempotence(client):
    make_account(client, "Current")
    good = "account,as_of,amount\nCurrent,2026-01-31,100.00\n"
    prev = client.post("/api/imports/snapshots/preview", files=_csv_file(good))
    assert prev.status_code == 200 and prev.json()["can_commit"] is True
    assert (
        prev.json()["rows"][0]["status"] == "new"
        and prev.json()["rows"][0]["amount_minor"] == 10000
    )
    assert client.post("/api/imports/snapshots/commit", files=_csv_file(good)).status_code == 200
    again = client.post("/api/imports/snapshots/commit", files=_csv_file(good))
    assert again.status_code == 200
    accounts = client.get("/api/accounts").json()
    assert len(client.get(f"/api/snapshots?account_id={accounts[0]['id']}").json()) == 1


def test_import_with_bad_rows_is_blocked(client):
    make_account(client, "Current")
    bad = "account,as_of,amount\nCurrent,2026-01-31,100.00\nNope,2026-01-31,1.00\n"
    assert client.post("/api/imports/snapshots/commit", files=_csv_file(bad)).status_code == 409
    assert client.get("/api/snapshots").json() == []
    assert (
        client.post("/api/imports/snapshots/preview", files=_csv_file("foo,bar\n1,2\n")).status_code
        == 422
    )


def test_export_endpoints_require_auth_and_are_audited(client, anon, app):
    acc = make_account(client)
    client.post(
        "/api/snapshots", json={"account_id": acc["id"], "as_of": "2026-01-31", "amount": "12.34"}
    )
    assert anon.get("/api/export/json").status_code == 401
    assert anon.get("/api/export/csv").status_code == 401
    data = client.get("/api/export/json")
    assert (
        data.status_code == 200
        and data.json()["tables"]["balance_snapshot"][0]["amount_minor"] == 1234
    )
    assert "user_account" not in data.json()["tables"]
    assert "attachment" in data.headers["content-disposition"]
    text = client.get("/api/export/csv")
    assert text.headers["content-type"].startswith("text/csv") and "12.34" in text.text
    assert "export.json" in audit_actions(app) and "export.csv" in audit_actions(app)


def test_a_duplicate_account_name_is_a_409_not_a_crash(client):
    acc = make_account(client)
    body = {
        "institution_id": acc["institution_id"],
        "name": acc["name"].upper(),
        "type": "current",
        "currency": "GBP",
        "owners": [{"member_id": acc["owners"][0]["member_id"], "share_bp": 10000}],
    }
    r = client.post("/api/accounts", json=body)
    assert r.status_code == 409 and "already exists" in r.json()["detail"]


def test_duplicate_owner_ids_are_rejected_not_collapsed(client):
    inst = client.post("/api/institutions", json={"name": "B"}).json()
    member = client.get("/api/members").json()[0]["id"]
    owners = [{"member_id": member, "share_bp": 3000}, {"member_id": member, "share_bp": 10000}]
    body = {
        "institution_id": inst["id"],
        "name": "X",
        "type": "current",
        "currency": "GBP",
        "owners": owners,
    }
    assert client.post("/api/accounts", json=body).status_code == 422
    acc = make_account(client, "Y")
    assert (
        client.put(f"/api/accounts/{acc['id']}/owners", json={"owners": owners}).status_code == 422
    )


def test_snapshots_and_rates_can_be_corrected_by_deleting_them(client, app):
    acc = make_account(client)
    wrong = client.post(
        "/api/snapshots",
        json={"account_id": acc["id"], "as_of": "2026-01-31", "amount": "10000.00"},
    ).json()
    rate = client.post(
        "/api/fx-rates", json={"as_of": "2026-01-01", "base": "USD", "quote": "GBP", "rate": "8"}
    ).json()
    token = client.headers.pop("X-CSRF-Token")
    assert client.delete(f"/api/snapshots/{wrong['id']}").status_code == 403  # CSRF applies
    client.headers["X-CSRF-Token"] = token
    assert client.delete(f"/api/snapshots/{wrong['id']}").status_code == 204
    assert client.delete(f"/api/snapshots/{wrong['id']}").status_code == 404
    assert client.delete(f"/api/fx-rates/{rate['id']}").status_code == 204
    assert client.delete("/api/fx-rates/99999").status_code == 404
    assert client.get("/api/snapshots").json() == [] and client.get("/api/fx-rates").json() == []
    fixed = client.post(
        "/api/snapshots", json={"account_id": acc["id"], "as_of": "2026-01-31", "amount": "1000.00"}
    )
    assert fixed.status_code == 201
    assert "snapshot.delete" in audit_actions(app) and "fx.delete" in audit_actions(app)


def test_unauthenticated_deletes_are_refused(anon):
    assert anon.delete("/api/snapshots/1").status_code == 401
    assert anon.delete("/api/fx-rates/1").status_code == 401


def test_overview_refuses_an_absurd_range(client):
    assert client.get("/api/reports/overview?start=1900-01-01&end=2026-01-01").status_code == 422
