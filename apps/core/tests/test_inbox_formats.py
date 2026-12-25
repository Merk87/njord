"""Unknown CSVs in the Inbox, and which account a file with no identifier of its own goes to."""

import json
from pathlib import Path

from api_helpers import make_account
from sqlalchemy import event
from test_inbox import (
    BARCLAYS_CSV,
    BARCLAYS_STATEMENT,
    MORTGAGE,
    REVOLUT,
    YONDER,
    one_person,
    target,
)

FIXTURES = Path(__file__).parent / "fixtures" / "synthetic" / "csv"
HARBOUR_NOV = (FIXTURES / "harbour_split.csv").read_bytes()  # Alex's November
HARBOUR = {
    "date": "Date",
    "date_order": "dmy",
    "description": ["Description"],
    "amount": {"money_in": "Paid in", "money_out": "Paid out"},
    "balance": "Balance",
}
SAM_NOV = (
    b"Date,Description,Paid in,Paid out,Balance\n"
    b'02/11/2026,Salary Sam,"1,800.00",,2300.00\n'
    b"04/11/2026,Kite Coffee,,3.80,2296.20\n"
    b"09/11/2026,Corner Shop,,8.20,2288.00\n"
)
DEC = (
    b"Date,Description,Paid in,Paid out,Balance\n"
    b'01/12/2026,Salary Sam,"1,800.00",,4088.00\n'
    b"05/12/2026,Gas bill,,64.20,4023.80\n"
    b"12/12/2026,Waterstones,,12.99,4010.81\n"
)
# A bank whose CSV names the account on every row: the file has an identifier of its own.
KITE_ACCOUNTS = (
    b"Date,Account,Description,Amount\n"
    b"03/11/2026,99-88-77 33334471,Kite Cinema,-12.50\n"
    b"09/11/2026,99-88-77 33334471,Corner Shop,-8.20\n"
    b"10/11/2026,99-88-77 55552290,Salary Alex,1800.00\n"
)
KITE = {
    "date": "Date",
    "description": ["Description"],
    "amount": {"signed": "Amount", "flip": False},
    "account": "Account",
    "currency": "EUR",
}


def post(client, path, files, assignments=None, formats=None):
    data = {"assignments": json.dumps(assignments or {})}
    if formats is not None:
        data["formats"] = formats if isinstance(formats, str) else json.dumps(formats)
    multipart = [("files", (name, content, "text/csv")) for name, content in files]
    return client.post(f"/api/inbox/{path}", files=multipart, data=data)


def entry(body, name):
    return next(f for f in body["files"] if f["name"] == name)


def save_format(client, data: bytes, mapping: dict, bank: str) -> int:
    r = client.post(
        "/api/imports/formats",
        files={"file": ("columns.csv", data, "text/csv")},
        data={"mapping": json.dumps(mapping), "bank": bank},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def members(client) -> list[int]:
    return sorted(m["id"] for m in client.get("/api/members").json())


def owned_by(client, name: str, member: int) -> dict:
    return make_account(client, name, owners=[{"member_id": member, "share_bp": 10000}])


def payments(client, account_id: int) -> int:
    return client.get(f"/api/transactions?account_id={account_id}").json()["total"]


def imports(client, account_id: int) -> list[dict]:
    return client.get(f"/api/accounts/{account_id}/imports").json()


# --- a CSV Njord does not know --------------------------------------------------------------


def test_unknown_csv_comes_back_with_the_guess_not_an_error(client):
    card = make_account(client, "Yonder card", "credit_card")
    files = [("h.csv", HARBOUR_NOV), ("y.csv", YONDER.encode())]
    body = post(client, "preview", files, {"y.csv::": card["id"]}).json()
    f = entry(body, "h.csv")
    assert f["error"] is None and f["targets"] == []
    needed = f["format_needed"]
    assert needed["header"] == ["Date", "Description", "Paid in", "Paid out", "Balance"]
    assert needed["mapping"]["amount"] == {"money_in": "Paid in", "money_out": "Paid out"}
    assert needed["banks"] == []
    # The same guess, serialised the same way, as the "Show Njord the columns" sheet gets.
    sheet = client.post(
        "/api/imports/formats/preview", files={"file": ("h.csv", HARBOUR_NOV, "text/csv")}
    ).json()
    assert {k: needed[k] for k in ("header", "mapping", "check", "unplaced")} == {
        k: sheet[k] for k in ("header", "mapping", "check", "unplaced")
    }
    # A file Njord knows says it has no format question.
    assert entry(body, "y.csv")["format_needed"] is None
    assert target(body, "y.csv")["account_id"] == card["id"]
    # Committing leaves it alone and imports the rest.
    done = post(client, "commit", files, {"y.csv::": card["id"]}).json()
    assert entry(done, "h.csv")["targets"] == [] and entry(done, "h.csv")["format_needed"]
    assert target(done, "y.csv")["result"]["status"] == "imported"


def test_a_file_with_no_usable_columns_is_an_error_not_a_question(client):
    f = post(client, "preview", [("notes.txt", b"hello")]).json()["files"][0]
    assert f["error"] and f["format_needed"] is None


def test_a_header_shared_by_two_banks_asks_which(client):
    harbour = save_format(client, HARBOUR_NOV, HARBOUR, "Harbour")
    kite = save_format(client, HARBOUR_NOV, HARBOUR, "Kite")
    f = entry(post(client, "preview", [("h.csv", HARBOUR_NOV)]).json(), "h.csv")
    assert f["error"] is None and f["targets"] == []
    assert f["format_needed"]["banks"] == [
        {"id": harbour, "bank": "Harbour"},
        {"id": kite, "bank": "Kite"},
    ]
    # Saying which bank reads the file.
    f = entry(
        post(client, "preview", [("h.csv", HARBOUR_NOV)], formats={"h.csv": kite}).json(), "h.csv"
    )
    assert f["error"] is None and f["format_needed"] is None
    (t,) = f["targets"]
    assert t["kind"] == "Kite CSV" and t["summary"]["read_as"] == "Kite"
    assert t["proposal"]["institution"] == "Kite"
    # With an account too, the file reads through the chosen bank's columns and imports.
    acct = make_account(client, "Joint Savings")
    picked = {"h.csv::": acct["id"]}
    t = target(
        post(client, "preview", [("h.csv", HARBOUR_NOV)], picked, {"h.csv": kite}).json(), "h.csv"
    )
    assert t["error"] is None and t["summary"]["new"] == 6 and t["summary"]["read_as"] == "Kite"
    done = post(client, "commit", [("h.csv", HARBOUR_NOV)], picked, {"h.csv": kite}).json()
    assert target(done, "h.csv")["result"]["status"] == "imported"
    assert imports(client, acct["id"])[0]["kind"] == "Kite CSV"


def test_a_format_id_that_is_not_the_files_is_the_files_error(client):
    save_format(client, HARBOUR_NOV, HARBOUR, "Harbour")
    other = save_format(client, KITE_ACCOUNTS, KITE, "Kite")
    for chosen in (other, 9999, 10**30, -1, 0):
        r = post(client, "preview", [("h.csv", HARBOUR_NOV)], formats={"h.csv": chosen})
        assert r.status_code == 200, (chosen, r.text)
        f = entry(r.json(), "h.csv")
        assert isinstance(f["error"], str) and f["error"], chosen
        assert f["targets"] == [] and f["format_needed"] is None


def test_the_formats_field_must_map_file_names_to_format_ids(client):
    deep = "[" * 1_000_000  # overflows the JSON reader's stack: refused, never a 500
    bad_fields = ("not json", "[1]", '{"h.csv": "3"}', '{"h.csv": true}', '{"h.csv": 1.5}', deep)
    for bad in bad_fields:
        for path in ("preview", "commit"):
            r = post(client, path, [("h.csv", HARBOUR_NOV)], formats=bad)
            assert r.status_code == 422, (bad[:20], r.text)
            assert isinstance(r.json()["detail"], str)
    r = client.post(
        "/api/inbox/preview",
        files=[("files", ("h.csv", HARBOUR_NOV, "text/csv"))],
        data={"assignments": deep},
    )
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)


# --- a file with no identifier of its own -----------------------------------------------------


def test_first_file_of_a_format_asks(client):
    lone = make_account(client, "Harbour Joint")  # the only account that looks like Harbour's
    save_format(client, HARBOUR_NOV, HARBOUR, "Harbour")
    t = target(post(client, "preview", [("h.csv", HARBOUR_NOV)]).json(), "h.csv")
    assert t["account_id"] is None and t["suggested_account_id"] is None
    assert t["kind"] == "Harbour CSV" and t["summary"]["read_as"] == "Harbour"
    assert t["proposal"] == {
        "institution": "Harbour",
        "type": "current",
        "currency": "GBP",
        "name": "Harbour account",
        "ref": None,
    }
    assert t["choices"][0]["id"] == lone["id"]  # the bank's own first
    done = post(client, "commit", [("h.csv", HARBOUR_NOV)]).json()
    assert target(done, "h.csv")["result"]["status"] == "needs account"
    assert payments(client, lone["id"]) == 0


def test_a_format_file_goes_to_its_only_account_by_itself(app, client):
    one_person(app)
    acct = make_account(client, "Joint Savings")
    save_format(client, HARBOUR_NOV, HARBOUR, "Harbour")
    done = post(client, "commit", [("nov.csv", HARBOUR_NOV)], {"nov.csv::": acct["id"]}).json()
    assert target(done, "nov.csv")["result"]["status"] == "imported"
    t = target(post(client, "preview", [("dec.csv", DEC)]).json(), "dec.csv")
    assert t["account_id"] == acct["id"] and t["account_name"] == "Joint Savings"
    assert t["suggested_account_id"] is None and t["matched_by"] == "format"
    assert t["summary"]["new"] == 3 and t["summary"]["read_as"] == "Harbour"
    done = post(client, "commit", [("dec.csv", DEC)]).json()
    assert target(done, "dec.csv")["result"]["status"] == "imported"
    assert payments(client, acct["id"]) == 9


def test_a_file_the_format_sent_to_an_account_can_still_become_a_new_one(app, client):
    one_person(app)
    (alex_id,) = members(client)
    alex = owned_by(client, "Alex Current", alex_id)
    save_format(client, HARBOUR_NOV, HARBOUR, "Harbour")
    post(client, "commit", [("nov.csv", HARBOUR_NOV)], {"nov.csv::": alex["id"]})
    # Another account's first Harbour file goes to Alex's by the format's history: "Not this account?" can
    # offer to create its own, so the file proposes the account it would be.
    t = target(post(client, "preview", [("sam.csv", SAM_NOV)]).json(), "sam.csv")
    assert t["account_id"] == alex["id"] and t["matched_by"] == "format"
    assert t["proposal"] == {
        "institution": "Harbour",
        "type": "current",
        "currency": "GBP",
        "name": "Harbour account",
        "ref": None,
    }


def test_a_format_whose_balance_is_owed_proposes_a_credit_card(client):
    save_format(client, HARBOUR_NOV, {**HARBOUR, "balance_owed": True}, "Kite")
    t = target(post(client, "preview", [("kite.csv", HARBOUR_NOV)]).json(), "kite.csv")
    assert t["account_id"] is None and t["proposal"]["type"] == "credit_card"
    assert t["proposal"]["institution"] == "Kite"


def test_two_accounts_one_format_always_asks(app, client):
    one_person(app)
    (alex_id,) = members(client)
    alex = owned_by(client, "Alex Current", alex_id)
    sam = owned_by(client, "Sam Current", alex_id)
    save_format(client, HARBOUR_NOV, HARBOUR, "Harbour")
    done = post(client, "commit", [("alex.csv", HARBOUR_NOV)], {"alex.csv::": alex["id"]}).json()
    assert target(done, "alex.csv")["result"]["status"] == "imported"
    # The format has served only Alex's account, so the other account's file would go there: the card says so,
    # and the person's answer wins.
    t = target(post(client, "preview", [("sam.csv", SAM_NOV)]).json(), "sam.csv")
    assert t["account_id"] == alex["id"] and t["matched_by"] == "format"  # R15: it says so
    done = post(client, "commit", [("sam.csv", SAM_NOV)], {"sam.csv::": sam["id"]}).json()
    t = target(done, "sam.csv")
    assert t["account_id"] == sam["id"] and t["result"]["status"] == "imported"
    assert t["matched_by"] is None
    assert (payments(client, alex["id"]), payments(client, sam["id"])) == (6, 3)
    # Now the format has served two accounts: every later file asks, the latest preselected.
    t = target(post(client, "preview", [("dec.csv", DEC)]).json(), "dec.csv")
    assert t["account_id"] is None and t["suggested_account_id"] == sam["id"]
    assert t["proposal"] is not None
    done = post(client, "commit", [("dec.csv", DEC)]).json()
    assert target(done, "dec.csv")["result"]["status"] == "needs account"
    assert (payments(client, alex["id"]), payments(client, sam["id"])) == (6, 3)


def test_an_undone_file_no_longer_counts_for_its_account(app, client):
    one_person(app)
    (alex_id,) = members(client)
    alex = owned_by(client, "Alex Current", alex_id)
    sam = owned_by(client, "Sam Current", alex_id)
    save_format(client, HARBOUR_NOV, HARBOUR, "Harbour")
    post(client, "commit", [("alex.csv", HARBOUR_NOV)], {"alex.csv::": alex["id"]})
    done = post(client, "commit", [("sam.csv", SAM_NOV)], {"sam.csv::": sam["id"]}).json()
    batch = target(done, "sam.csv")["result"]["batch_id"]
    assert client.delete(f"/api/imports/{batch}").status_code == 200
    t = target(post(client, "preview", [("dec.csv", DEC)]).json(), "dec.csv")
    assert t["account_id"] == alex["id"]  # only Alex's account holds the format's payments now


def test_files_of_one_format_in_one_request_ask_as_the_preview_did(app, client):
    one_person(app)
    acct = make_account(client, "Joint Savings")
    save_format(client, HARBOUR_NOV, HARBOUR, "Harbour")
    files = [("nov.csv", HARBOUR_NOV), ("dec.csv", DEC)]
    done = post(client, "commit", files, {"nov.csv::": acct["id"]}).json()
    assert target(done, "nov.csv")["result"]["status"] == "imported"
    # The preview asked about December too: importing November first does not answer for it.
    assert target(done, "dec.csv")["result"]["status"] == "needs account"
    assert payments(client, acct["id"]) == 6


def test_a_format_file_with_its_own_account_column_matches_by_it(client):
    alex_id, _ = members(client)
    save_format(client, KITE_ACCOUNTS, KITE, "Kite")
    body = post(client, "preview", [("k.csv", KITE_ACCOUNTS)]).json()
    found = {t["file_account"]: t for t in entry(body, "k.csv")["targets"]}
    assert set(found) == {"99-88-77 33334471", "99-88-77 55552290"}
    first = found["99-88-77 33334471"]
    assert first["account_id"] is None and first["suggested_account_id"] is None
    assert first["proposal"] == {
        "institution": "Kite",
        "type": "current",
        "currency": "EUR",
        "name": "Kite ••4471",
        "ref": "99-88-77 33334471",
    }
    r = client.post(
        "/api/inbox/accounts",
        json=first["proposal"] | {"owners": [{"member_id": alex_id, "share_bp": 10000}]},
    )
    assert r.status_code == 201, r.text
    made = r.json()["id"]
    done = post(client, "commit", [("k.csv", KITE_ACCOUNTS)]).json()
    found = {t["file_account"]: t for t in entry(done, "k.csv")["targets"]}
    assert found["99-88-77 33334471"]["account_id"] == made
    assert found["99-88-77 33334471"]["result"]["added"] == 2
    # The other account in the file has an identifier of its own: it is never sent to the one
    # account the format has served.
    other = found["99-88-77 55552290"]
    assert other["account_id"] is None and other["suggested_account_id"] is None
    assert other["result"]["status"] == "needs account"


def test_a_file_naming_its_account_does_not_answer_for_a_blank_file_of_its_format(app, client):
    one_person(app)
    kite = make_account(client, "Kite Current", currency="EUR")
    save_format(client, KITE_ACCOUNTS, KITE, "Kite")
    named = b"Date,Account,Description,Amount\n03/11/2026,99-88-77 33334471,Kite Cinema,-12.50\n"
    blank = (
        b"Date,Account,Description,Amount\n"
        b"12/11/2026,,Corner Shop,-4.10\n"
        b"14/11/2026,,Kite Fuel,-30.00\n"
    )
    files = [("a.csv", named), ("b.csv", blank)]
    picked = {"a.csv::99-88-77 33334471": kite["id"]}
    shown = post(client, "preview", files, picked).json()
    assert target(shown, "b.csv")["account_id"] is None
    done = post(client, "commit", files, picked).json()
    assert target(done, "a.csv")["result"]["status"] == "imported"
    blank_target = target(done, "b.csv")
    assert blank_target["account_id"] is None  # as the preview said
    assert blank_target["result"]["status"] == "needs account"
    assert payments(client, kite["id"]) == 1


def test_a_deleted_formats_id_is_never_given_to_a_new_bank(client):
    alex = make_account(client, "Alex Current")
    harbour = save_format(client, HARBOUR_NOV, HARBOUR, "Harbour")
    post(client, "commit", [("alex.csv", HARBOUR_NOV)], {"alex.csv::": alex["id"]})
    assert client.delete(f"/api/imports/formats/{harbour}").status_code == 204
    kite = save_format(client, HARBOUR_NOV, HARBOUR, "Kite")
    assert kite != harbour
    t = target(post(client, "preview", [("dec.csv", DEC)]).json(), "dec.csv")
    assert t["summary"]["read_as"] == "Kite"
    assert t["account_id"] is None and t["suggested_account_id"] is None  # Kite's first file
    listed = {f["bank"]: f for f in client.get("/api/imports/formats").json()}
    assert listed["Kite"]["used"]["files"] == 0


def test_a_closed_account_is_never_chosen_by_itself(app, client):
    one_person(app)
    old = make_account(client, "Old Joint")
    save_format(client, HARBOUR_NOV, HARBOUR, "Harbour")
    post(client, "commit", [("nov.csv", HARBOUR_NOV)], {"nov.csv::": old["id"]})
    assert client.post(f"/api/accounts/{old['id']}/close", json={"on": "2026-11-30"}).is_success
    t = target(post(client, "preview", [("dec.csv", DEC)]).json(), "dec.csv")
    assert t["account_id"] is None and t["suggested_account_id"] is None
    done = post(client, "commit", [("dec.csv", DEC)]).json()
    assert target(done, "dec.csv")["result"]["status"] == "needs account"
    assert payments(client, old["id"]) == 6


def test_a_closed_account_still_counts_among_those_a_format_served(app, client):
    one_person(app)
    (alex_id,) = members(client)
    alex = owned_by(client, "Alex Current", alex_id)
    sam = owned_by(client, "Sam Current", alex_id)
    save_format(client, HARBOUR_NOV, HARBOUR, "Harbour")
    post(client, "commit", [("sam.csv", SAM_NOV)], {"sam.csv::": sam["id"]})
    post(client, "commit", [("alex.csv", HARBOUR_NOV)], {"alex.csv::": alex["id"]})
    assert client.post(f"/api/accounts/{alex['id']}/close", json={"on": "2026-11-30"}).is_success
    t = target(post(client, "preview", [("dec.csv", DEC)]).json(), "dec.csv")
    # Two accounts were served, one since closed: it still asks, and never picks Sam's by itself.
    # The latest import into an account still open (Sam's; Alex's came later) is preselected.
    assert t["account_id"] is None and t["suggested_account_id"] == sam["id"]


def test_a_target_says_when_the_format_chose_its_account(app, client):
    one_person(app)
    alex = make_account(client, "Alex Current")
    pay = make_account(client, "Barclays Pay")
    save_format(client, HARBOUR_NOV, HARBOUR, "Harbour")
    done = post(client, "commit", [("nov.csv", HARBOUR_NOV)], {"nov.csv::": alex["id"]}).json()
    assert target(done, "nov.csv")["matched_by"] is None  # the person chose it
    key = target(post(client, "preview", [("b.csv", BARCLAYS_CSV.encode())]).json(), "b.csv")["key"]
    post(client, "commit", [("b.csv", BARCLAYS_CSV.encode())], {key: pay["id"]})
    files = [("dec.csv", DEC), ("b.csv", BARCLAYS_CSV.encode()), ("y.csv", YONDER.encode())]
    body = post(client, "preview", files).json()
    by_format = target(body, "dec.csv")
    assert by_format["account_id"] == alex["id"] and by_format["matched_by"] == "format"
    by_ref = target(body, "b.csv")
    assert by_ref["account_id"] == pay["id"] and by_ref["matched_by"] is None
    assert target(body, "y.csv")["account_id"] is None  # no Yonder card: no account at all
    assert target(body, "y.csv")["matched_by"] is None
    assigned = target(
        post(client, "preview", [("dec.csv", DEC)], {"dec.csv::": alex["id"]}).json(), "dec.csv"
    )
    assert assigned["account_id"] == alex["id"] and assigned["matched_by"] is None


def test_a_balance_note_is_not_a_warning(client):
    alex = make_account(client, "Alex Current")
    save_format(client, HARBOUR_NOV, {**HARBOUR, "balance": None}, "Harbour")
    answer = {"nov.csv::": alex["id"]}
    t = target(post(client, "preview", [("nov.csv", HARBOUR_NOV)], answer).json(), "nov.csv")
    assert t["summary"]["warnings"] == [] and t["summary"]["can_commit"] is True
    assert t["summary"]["balance_note"] == (
        "Njord will not record balances from this file: this file has no balance column."
    )
    done = target(post(client, "commit", [("nov.csv", HARBOUR_NOV)], answer).json(), "nov.csv")
    assert done["result"]["status"] == "imported"
    assert done["result"]["balance_note"] == (
        "Balances were not recorded: this file has no balance column."
    )


# --- the account choices ----------------------------------------------------------------------


def test_choices_carry_owners_and_last_four(client):
    alex_id, sam_id = members(client)
    joint = client.post(
        "/api/inbox/accounts",
        json={
            "name": "Joint Bills",
            "type": "current",
            "currency": "GBP",
            "institution": "Northbank",
            "ref": "20-00-00 12342290",
            "owners": [
                {"member_id": sam_id, "share_bp": 5000},
                {"member_id": alex_id, "share_bp": 5000},
            ],
        },
    ).json()
    short = client.post(
        "/api/inbox/accounts",
        json={
            "name": "Kite Pot",
            "type": "savings",
            "currency": "GBP",
            "institution": "Kite",
            "ref": "Pot 123",
            "owners": [{"member_id": sam_id, "share_bp": 10000}],
        },
    ).json()
    solo = owned_by(client, "Alex Current", alex_id)
    t = target(post(client, "preview", [("y.csv", YONDER.encode())]).json(), "y.csv")
    choices = {c["id"]: c for c in t["choices"]}
    assert choices[joint["id"]] == {
        "id": joint["id"],
        "name": "Joint Bills",
        "institution": "Northbank",
        "owners": [alex_id, sam_id],
        "last4": "2290",
    }
    assert choices[short["id"]]["owners"] == [sam_id] and choices[short["id"]]["last4"] is None
    assert choices[solo["id"]]["owners"] == [alex_id] and choices[solo["id"]]["last4"] is None


def test_choices_are_read_once_per_request(app, client):
    make_account(client, "Barclays Pay")
    make_account(client, "Joint Savings")
    seen: list[str] = []

    def count(conn, cursor, statement, parameters, context, executemany):
        seen.append(statement)

    def owner_reads(files) -> int:
        seen.clear()
        assert post(client, "preview", files).status_code == 200
        return sum("account_owner" in s for s in seen)

    event.listen(app.state.engine, "before_cursor_execute", count)
    try:
        one = owner_reads([("y.csv", YONDER.encode())])
        many = owner_reads(
            [
                ("y.csv", YONDER.encode()),
                ("rev.pdf", REVOLUT),
                ("jan.pdf", BARCLAYS_STATEMENT),
                ("b.csv", BARCLAYS_CSV.encode()),
            ]
        )
    finally:
        event.remove(app.state.engine, "before_cursor_execute", count)
    assert one == many == 1


# --- what a commit says -----------------------------------------------------------------------


def test_commit_result_carries_the_batch_id(client):
    card = make_account(client, "Yonder card", "credit_card")
    pay = make_account(client, "Barclays Pay")
    savings = make_account(client, "Joint Savings")
    save_format(client, HARBOUR_NOV, HARBOUR, "Harbour")
    statement_key = target(
        post(client, "preview", [("jan.pdf", BARCLAYS_STATEMENT)]).json(), "jan.pdf"
    )["key"]
    files = [
        ("y.csv", YONDER.encode()),
        ("jan.pdf", BARCLAYS_STATEMENT),
        ("h.csv", HARBOUR_NOV),
        ("b.csv", BARCLAYS_CSV.encode()),  # names a bank account Njord has not seen
    ]
    body = post(
        client,
        "commit",
        files,
        {statement_key: pay["id"], "h.csv::": savings["id"], "y.csv::": card["id"]},
    ).json()
    for name, account in (("y.csv", card), ("jan.pdf", pay), ("h.csv", savings)):
        result = target(body, name)["result"]
        assert result["status"] == "imported", (name, result)
        assert result["batch_id"] == imports(client, account["id"])[0]["batch_id"], name
    assert target(body, "y.csv")["result"]["balances_recorded"] is False  # no balance column
    assert target(body, "jan.pdf")["result"]["balances_recorded"] is True  # the statement's
    assert target(body, "h.csv")["result"]["balances_recorded"] is True  # the running balance
    assert target(body, "y.csv")["summary"]["read_as"] is None
    assert target(body, "h.csv")["summary"]["read_as"] == "Harbour"
    asked = target(body, "b.csv")["result"]
    assert asked["status"] == "needs account"
    assert asked["batch_id"] is None and asked["balances_recorded"] is False
    # A file with a bad row is held back, and says nothing was recorded.
    bad = DEC.replace(b"12/12/2026", b"31/31/2026")
    answer = {"bad.csv::": savings["id"]}
    held = target(post(client, "commit", [("bad.csv", bad)], answer).json(), "bad.csv")
    assert held["account_id"] == savings["id"] and held["result"]["status"] == "blocked"
    assert held["result"]["batch_id"] is None and held["result"]["balances_recorded"] is False


def test_a_file_with_rows_it_cannot_read_says_why_it_is_left_out(client):
    alex = make_account(client, "Alex Current")
    save_format(client, HARBOUR_NOV, HARBOUR, "Harbour")
    answer = {"dec.csv::": alex["id"]}
    total = DEC + b"Total,,1800.00,77.19,\n"  # a bank's closing line under the rows: line 5
    t = target(post(client, "preview", [("dec.csv", total)], answer).json(), "dec.csv")
    assert t["summary"]["error"] == 1 and t["summary"]["can_commit"] is False
    assert t["summary"]["detail"] == "1 row cannot be read (line 5: the date is not readable)"
    held = target(post(client, "commit", [("dec.csv", total)], answer).json(), "dec.csv")
    assert held["result"]["status"] == "blocked"
    assert held["result"]["message"] == "1 row cannot be read (line 5: the date is not readable)"
    # Several: the first is named, and never what a cell holds.
    worse = DEC.replace(b"01/12/2026", b"Opening").replace(b"64.20", b"lots") + b"Total,,,,\n"
    t = target(post(client, "preview", [("dec.csv", worse)], answer).json(), "dec.csv")
    assert t["summary"]["detail"] == (
        "3 rows cannot be read (first at line 2: the date is not readable)"
    )


def test_a_barclays_row_it_cannot_read_never_repeats_the_cell(client):
    acct = make_account(client, "Barclays Current")
    text = BARCLAYS_CSV + "2,16/11/2026,20-00-00 12345678,12.3x5,Groceries,SHOP\r\n"
    files = [("b.csv", text.encode())]
    key = target(post(client, "preview", files).json(), "b.csv")["key"]
    t = target(post(client, "preview", files, {key: acct["id"]}).json(), "b.csv")
    assert t["summary"]["detail"] == "1 row cannot be read (line 3: not a valid amount)"


def test_commit_results_count_the_balances_they_recorded(client):
    card = make_account(client, "Yonder card", "credit_card")
    pay = make_account(client, "Barclays Pay")
    savings = make_account(client, "Joint Savings")
    make_account(client, "Barclays Home", "mortgage")
    save_format(client, HARBOUR_NOV, HARBOUR, "Harbour")
    statement_key = target(
        post(client, "preview", [("jan.pdf", BARCLAYS_STATEMENT)]).json(), "jan.pdf"
    )["key"]
    files = [
        ("y.csv", YONDER.encode()),
        ("jan.pdf", BARCLAYS_STATEMENT),
        ("h.csv", HARBOUR_NOV),
        ("m.pdf", MORTGAGE),
    ]
    body = post(
        client,
        "commit",
        files,
        {statement_key: pay["id"], "h.csv::": savings["id"], "y.csv::": card["id"]},
    ).json()
    result = {name: target(body, name)["result"] for name, _ in files}
    # A CSV read through a saved format: one balance a day but the newest, five here.
    assert result["h.csv"]["balances"] == 5 == imports(client, savings["id"])[0]["balances"]
    # A statement: the balances its import made, as undoing it would remove them.
    assert result["jan.pdf"]["balances"] == imports(client, pay["id"])[0]["balances"] > 0
    assert result["y.csv"]["balances"] == 0 and payments(client, card["id"]) > 0
    assert result["m.pdf"]["balances"] == 1  # a mortgage summary brings balances only
    for r in result.values():
        assert r["balances_recorded"] is (r["balances"] > 0)


def test_a_proposal_from_a_long_bank_name_can_be_created(client):
    # A format's bank may be named in 120 characters; an institution's name holds 100.
    bank = "Harbour " + "Building Society " * 7
    assert len(bank) > 100
    save_format(client, HARBOUR_NOV, HARBOUR, bank[:120])
    proposal = target(post(client, "preview", [("h.csv", HARBOUR_NOV)]).json(), "h.csv")["proposal"]
    alex_id, _ = members(client)
    r = client.post(
        "/api/inbox/accounts",
        json={**proposal, "owners": [{"member_id": alex_id, "share_bp": 10000}]},
    )
    assert r.status_code == 201, r.text
    assert len(proposal["institution"]) == 100
