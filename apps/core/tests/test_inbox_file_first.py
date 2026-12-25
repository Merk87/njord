"""File-first import: a file that matches no account proposes one, and it can be created in place."""

from api_helpers import audit_actions, make_account
from test_inbox import (
    BARCLAYS_CSV,
    BARCLAYS_STATEMENT,
    MORTGAGE,
    REVOLUT,
    YONDER,
    one_person,
    post,
    target,
)


def _members(client):
    return [m["id"] for m in client.get("/api/members").json()]


def _body(client, **over):
    alex, sam = _members(client)
    body = {
        "name": "Barclays ••5678",
        "type": "current",
        "currency": "GBP",
        "institution": "Barclays",
        "ref": "11-22-33 12345678",
        "owners": [{"member_id": alex, "share_bp": 5000}, {"member_id": sam, "share_bp": 5000}],
    }
    return body | over


def test_unknown_barclays_statement_proposes_the_account(client):
    t = target(post(client, "preview", [("jan.pdf", BARCLAYS_STATEMENT)]).json(), "jan.pdf")
    p = t["proposal"]
    assert p["institution"] == "Barclays" and p["type"] == "current" and p["currency"] == "GBP"
    assert p["name"].endswith("••5678") and p["name"] == "Barclays ••5678"
    assert p["ref"] == t["file_account"] == "11-22-33 12345678"
    assert "12345678" not in p["name"]
    assert t["suggested_account_id"] is None


def test_a_barclays_csv_proposes_from_its_account_column(client):
    t = target(post(client, "preview", [("b.csv", BARCLAYS_CSV.encode())]).json(), "b.csv")
    assert t["proposal"]["name"] == "Barclays ••5678"
    assert t["proposal"]["ref"] == "20-00-00 12345678"


def test_revolut_and_yonder_and_mortgage_proposals(client):
    body = post(
        client,
        "preview",
        [("rev.pdf", REVOLUT), ("y.csv", YONDER.encode()), ("m.pdf", MORTGAGE)],
    ).json()
    rev = {t["file_account"]: t["proposal"] for t in next(iter(body["files"]))["targets"]}
    assert rev["Revolut GBP"] == {
        "institution": "Revolut",
        "type": "current",
        "currency": "GBP",
        "name": "Revolut GBP",
        "ref": None,  # a currency, not an account: nothing to remember
    }
    assert rev["Revolut USD"]["currency"] == "USD" and rev["Revolut USD"]["name"] == "Revolut USD"
    y = target(body, "y.csv")["proposal"]
    assert (y["institution"], y["type"], y["currency"], y["name"]) == (
        "Yonder",
        "credit_card",
        "GBP",
        "Yonder card",
    )
    assert y["ref"] is None
    m = target(body, "m.pdf")["proposal"]
    assert (m["institution"], m["type"], m["name"], m["ref"]) == (
        "Barclays",
        "mortgage",
        "Barclays mortgage",
        None,
    )


def test_a_file_that_found_its_account_has_no_proposal(app, client):
    one_person(app)
    make_account(client, "Yonder card", "credit_card")
    t = target(post(client, "preview", [("y.csv", YONDER.encode())]).json(), "y.csv")
    assert t["account_id"] is not None and t["proposal"] is None
    assert t["suggested_account_id"] is None


def test_choices_list_every_active_account_bank_first(client):
    monzo = make_account(client, "Monzo", "current")
    other = make_account(client, "Holiday", "savings")
    home = make_account(client, "Barclays Home", "mortgage")
    pay = make_account(client, "Barclays Pay", "current")
    closed = make_account(client, "Old", "current")
    client.post(f"/api/accounts/{closed['id']}/close", json={"on": "2026-01-01"})
    t = target(post(client, "preview", [("jan.pdf", BARCLAYS_STATEMENT)]).json(), "jan.pdf")
    ids = [c["id"] for c in t["choices"]]
    assert ids == [home["id"], pay["id"], monzo["id"], other["id"]]  # the bank's first
    assert t["choices"][1] == {
        "id": pay["id"],
        "name": "Barclays Pay",
        "institution": "Bank Barclays Pay",
        "owners": [_members(client)[0]],  # R5: who owns it and its last four digits
        "last4": None,
    }


def test_proposal_name_is_unique_at_the_bank(client):
    inst = client.post("/api/institutions", json={"name": "Barclays"}).json()
    owners = [{"member_id": _members(client)[0], "share_bp": 10000}]
    for name in ("Barclays ••5678", "Barclays ••5678 2"):
        r = client.post(
            "/api/accounts",
            json={
                "institution_id": inst["id"],
                "name": name,
                "type": "current",
                "currency": "GBP",
                "owners": owners,
            },
        )
        assert r.status_code == 201
    t = target(post(client, "preview", [("jan.pdf", BARCLAYS_STATEMENT)]).json(), "jan.pdf")
    assert t["proposal"]["name"] == "Barclays ••5678 3"


def test_create_from_proposal_then_preview_matches_by_itself(app, client):
    first = target(post(client, "preview", [("jan.pdf", BARCLAYS_STATEMENT)]).json(), "jan.pdf")
    proposal = first["proposal"]
    r = client.post(
        "/api/inbox/accounts",
        json=_body(client, **{k: proposal[k] for k in ("name", "type", "currency", "ref")})
        | {"institution": "barclays"},
    )
    assert r.status_code == 201, r.text
    account = r.json()
    assert account["name"] == "Barclays ••5678" and account["institution"] == "barclays"
    assert [o["share_bp"] for o in account["owners"]] == [5000, 5000]
    assert "account.create" in audit_actions(app)
    again = target(post(client, "preview", [("jan.pdf", BARCLAYS_STATEMENT)]).json(), "jan.pdf")
    assert again["account_id"] == account["id"] and again["proposal"] is None
    done = target(post(client, "commit", [("jan.pdf", BARCLAYS_STATEMENT)]).json(), "jan.pdf")
    assert done["result"]["status"] == "imported"


def test_create_finds_the_institution_ignoring_case_and_makes_it_otherwise(client):
    make_account(client, "Anything", "current")
    r = client.post("/api/inbox/accounts", json=_body(client, institution="bank anything"))
    assert r.status_code == 201
    insts = client.get("/api/institutions").json()
    assert [i["name"] for i in insts].count("Bank Anything") == 1 and len(insts) == 1
    r = client.post("/api/inbox/accounts", json=_body(client, institution="Newbank", ref=None))
    assert r.status_code == 201
    assert "Newbank" in [i["name"] for i in client.get("/api/institutions").json()]


def test_create_from_proposal_409_on_taken_name(client):
    assert client.post("/api/inbox/accounts", json=_body(client)).status_code == 201
    r = client.post("/api/inbox/accounts", json=_body(client, name="barclays ••5678", ref=None))
    assert r.status_code == 409
    assert "Barclays ••5678".lower() in r.json()["detail"].lower()


def test_a_reference_already_used_by_an_account_is_refused(client):
    assert client.post("/api/inbox/accounts", json=_body(client)).status_code == 201
    r = client.post("/api/inbox/accounts", json=_body(client, name="Another"))
    assert r.status_code == 409


def test_single_owner_type_refuses_two_owners(client):
    r = client.post("/api/inbox/accounts", json=_body(client, type="cash_isa"))
    assert r.status_code == 422
    assert client.get("/api/accounts").json() == []


def test_shares_must_total_ten_thousand_and_a_failed_create_leaves_nothing(client):
    alex = _members(client)[0]
    r = client.post(
        "/api/inbox/accounts",
        json=_body(client, institution="Newbank", owners=[{"member_id": alex, "share_bp": 5000}]),
    )
    assert r.status_code == 422
    assert client.get("/api/institutions").json() == []


def test_the_reference_is_at_most_forty_characters(client):
    assert client.post("/api/inbox/accounts", json=_body(client, ref="x" * 41)).status_code == 422
    assert client.post("/api/inbox/accounts", json=_body(client, ref="x" * 40)).status_code == 201


def test_create_needs_csrf(client):
    token = client.headers.pop("X-CSRF-Token")
    assert client.post("/api/inbox/accounts", json=_body(client)).status_code == 403
    r = client.post("/api/inbox/accounts", json=_body(client), headers={"X-CSRF-Token": token})
    assert r.status_code == 201


def _revolut_gbp_proposal(client):
    body = post(client, "preview", [("rev.pdf", REVOLUT)]).json()
    return next(t for t in body["files"][0]["targets"] if t["file_account"] == "Revolut GBP")


def test_a_revolut_statement_proposes_no_reference(client):
    assert _revolut_gbp_proposal(client)["proposal"]["ref"] is None


def test_two_people_can_each_create_a_revolut_gbp_account_and_the_next_file_asks(client):
    alex, sam = _members(client)
    p = _revolut_gbp_proposal(client)["proposal"]
    for who, name in ((alex, "Alex Revolut GBP"), (sam, "Sam Revolut GBP")):
        r = client.post(
            "/api/inbox/accounts",
            json=p | {"name": name, "owners": [{"member_id": who, "share_bp": 10000}]},
        )
        assert r.status_code == 201, r.text
    t = _revolut_gbp_proposal(client)
    assert t["account_id"] is None and t["proposal"] is not None  # asked, never merged silently
    assert len(t["choices"]) == 2
