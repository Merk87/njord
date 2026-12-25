"""Stored import formats and the preview the "Show Njord the columns" sheet calls."""

import json
import logging
from pathlib import Path

from api_helpers import audit_actions
from sqlalchemy import select

from njord.db import session_scope
from njord.models import ImportBatch

FIXTURES = Path(__file__).parent / "fixtures" / "synthetic" / "csv"
PREVIEW = "/api/imports/formats/preview"
FORMATS = "/api/imports/formats"


def read(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def upload(data: bytes, name: str = "statement.csv") -> dict:
    return {"file": (name, data, "text/csv")}


def preview(client, data: bytes, mapping: dict | None = None, **extra):
    form = {"mapping": json.dumps(mapping)} if mapping is not None else {}
    return client.post(PREVIEW, files=upload(data), data=form | extra)


def save(client, data: bytes, mapping: dict, bank: str = "Harbour"):
    return client.post(
        FORMATS, files=upload(data), data={"mapping": json.dumps(mapping), "bank": bank}
    )


def harbour_mapping(client) -> dict:
    return preview(client, read("harbour_split.csv")).json()["mapping"]


def test_preview_without_a_mapping_returns_the_guess(client):
    r = preview(client, read("harbour_split.csv"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["header"] == ["Date", "Description", "Paid in", "Paid out", "Balance"]
    assert body["mapping"]["amount"] == {"money_in": "Paid in", "money_out": "Paid out"}
    assert body["row_count"] == 6 and body["errors"] == 0
    assert len(body["rows"]) <= 20
    assert body["rows"][0] == {
        "line": 2,
        "posted_on": "2026-11-01",
        "description": "SALARY NORTHWIND LTD",
        "amount_minor": 250000,
        "balance_minor": 320000,
        "error": None,
    }
    assert body["balance_check"]["state"] == "ok"
    assert body["balance_check"]["bad_lines"] == []
    assert [c["role"] for c in body["columns"]] == [
        "date",
        "description",
        "money_in",
        "money_out",
        "balance",
    ]
    assert [c["name"] for c in body["columns"]] == body["header"]
    assert body["direction_values"] == []
    assert body["unplaced"] == []
    assert len(body["raw_rows"]) == 5
    assert body["raw_rows"][0] == ["01/11/2026", "SALARY NORTHWIND LTD", "2,500.00", "", "3200.00"]


def test_preview_with_a_mapping_uses_it(client):
    mapping = harbour_mapping(client)
    # Reading the dates the other way round changes them; the check list is empty as nothing is guessed.
    mapping["date_order"] = "mdy"
    body = preview(client, read("harbour_split.csv"), mapping).json()
    assert body["mapping"]["date_order"] == "mdy"
    assert body["check"] == []
    assert body["rows"][0]["posted_on"] == "2026-01-11"
    assert body["dates"]["both_ways"] is False  # 14/11/2026 is not a month-first date
    assert body["dates"]["first"] == "2026-01-11" and body["dates"]["last"] == "2026-03-11"


def test_preview_dates_read_both_ways(client):
    data = b"Date,Description,Amount\n01/02/2026,Shop,-1.00\n03/04/2026,Cafe,-2.00\n"
    mapping = preview(client, data).json()["mapping"]
    mapping["date_order"] = "dmy"
    dates = preview(client, data, mapping).json()["dates"]
    assert dates == {
        "both_ways": True,
        "first": "2026-02-01",
        "last": "2026-04-03",
        "other_first": "2026-01-02",
        "other_last": "2026-03-04",
    }
    mapping["date_order"] = "mdy"
    dates = preview(client, data, mapping).json()["dates"]
    assert dates["first"] == "2026-01-02" and dates["other_first"] == "2026-02-01"
    # Dates that read one way only
    dates = preview(client, read("harbour_split.csv"), harbour_mapping(client)).json()["dates"]
    assert dates == {
        "both_ways": False,
        "first": "2026-11-01",
        "last": "2026-11-28",
        "other_first": None,
        "other_last": None,
    }


def test_preview_direction_values_and_roles(client):
    data = (
        b"Date,Description,Value,Type\n"
        b"01/11/2026,Shop,5.00,Debit\n02/11/2026,Pay,50.00,Credit\n03/11/2026,Cafe,3.00,Debit\n"
    )
    body = preview(client, data).json()
    if "direction" in body["mapping"]["amount"]:
        assert sorted(body["direction_values"]) == ["Credit", "Debit"]
        assert [c["role"] for c in body["columns"]][2:] == ["value", "direction"]
    mapping = {
        "date": "Date",
        "date_order": "dmy",
        "description": ["Description"],
        "amount": {"value": "Value", "direction": "Type", "out_words": ["debit"]},
    }
    body = preview(client, data, mapping).json()
    assert sorted(body["direction_values"]) == ["Credit", "Debit"]
    assert body["rows"][0]["amount_minor"] == -500 and body["rows"][1]["amount_minor"] == 5000


def test_preview_row_errors_never_repeat_the_cell(client):
    data = b"Date,Description,Amount\n01/11/2026,Shop,-1.00\n02/11/2026,Cafe,SECRET99\n"
    mapping = {"date": "Date", "description": ["Description"], "amount": {"signed": "Amount"}}
    body = preview(client, data, mapping).json()
    assert body["errors"] == 1
    assert body["rows"][1]["error"] and "SECRET99" not in body["rows"][1]["error"]
    assert body["rows"][1]["amount_minor"] is None


def test_preview_raw_rows_are_padded_and_trimmed_to_the_header(client):
    data = b"Date,Description,Amount\n01/11/2026,Shop\n02/11/2026,Cafe,-2.00,extra\n"
    mapping = {"date": "Date", "description": ["Description"], "amount": {"signed": "Amount"}}
    body = preview(client, data, mapping).json()
    assert body["raw_rows"] == [["01/11/2026", "Shop", ""], ["02/11/2026", "Cafe", "-2.00"]]


def test_preview_is_capped_to_twenty_rows_and_five_raw_rows(client):
    lines = "".join(f"{d:02d}/11/2026,Shop {d},-1.00\n" for d in range(1, 29))
    data = ("Date,Description,Amount\n" + lines).encode()
    body = preview(client, data).json()
    assert body["row_count"] == 28 and len(body["rows"]) == 20 and len(body["raw_rows"]) == 5


def test_preview_bad_input_is_422_with_a_plain_message(client):
    good = read("harbour_split.csv")
    mapping = harbour_mapping(client)
    cases = [
        preview(client, good, {"date": "Nope"}),
        preview(client, good, mapping | {"date": "Missing column"}),
        client.post(PREVIEW, files=upload(good), data={"mapping": "{not json"}),
        client.post(PREVIEW, files=upload(good), data={"mapping": "[1, 2]"}),
        preview(client, b"\x00\x01\x02 not a csv"),
        preview(client, b"just one line without a header"),
        preview(client, (",".join(["a" * 201, "b" * 201, "c" * 201]) + "\n1,2,3\n").encode()),
    ]
    for r in cases:
        assert r.status_code == 422, r.text
        assert isinstance(r.json()["detail"], str)


def test_save_list_delete_and_audit(client, app):
    mapping = harbour_mapping(client)
    r = save(client, read("harbour_split.csv"), mapping, bank="  Harbour ")
    assert r.status_code == 201, r.text
    made = r.json()
    assert made["bank"] == "Harbour" and made["mapping"] == mapping
    assert made["header"] == ["Date", "Description", "Paid in", "Paid out", "Balance"]
    assert made["created_at"]
    listed = client.get(FORMATS).json()
    assert listed == [
        {
            "id": made["id"],
            "bank": "Harbour",
            "header": made["header"],
            "created_at": made["created_at"],
            "used": {"files": 0, "accounts": []},
        }
    ]
    assert client.delete(f"{FORMATS}/{made['id']}").status_code == 204
    assert client.get(FORMATS).json() == []
    assert client.delete(f"{FORMATS}/{made['id']}").status_code == 404
    actions = audit_actions(app)
    assert "import.format.add" in actions and "import.format.delete" in actions


def test_audit_details_carry_the_format_id_only(client, app):
    from njord.models import AuditEvent

    made = save(client, read("harbour_split.csv"), harbour_mapping(client)).json()
    client.delete(f"{FORMATS}/{made['id']}")
    with session_scope(app.state.engine) as s:
        events = s.scalars(
            select(AuditEvent).where(AuditEvent.action.like("import.format.%"))
        ).all()
        assert len(events) == 2
        for e in events:
            assert json.loads(e.detail_json) == {"format": made["id"]}
            assert "Harbour" not in e.detail_json and "Paid" not in e.detail_json


def test_used_counts_files_and_accounts_of_a_format(client, app):
    made = save(client, read("harbour_split.csv"), harbour_mapping(client)).json()
    from api_helpers import make_account

    account = make_account(client, name="Sam Current")
    other = make_account(client, name="Alex Joint")
    parser = f"tx_format:{made['id']}/1"
    with session_scope(app.state.engine) as s:
        s.add_all(
            [
                ImportBatch(file_sha256="a" * 64, parser=parser, account_id=account["id"]),
                ImportBatch(file_sha256="b" * 64, parser=parser, account_id=account["id"]),
                ImportBatch(file_sha256="c" * 64, parser=parser, account_id=other["id"]),
                ImportBatch(
                    file_sha256="d" * 64, parser=parser, account_id=other["id"], status="undone"
                ),
                ImportBatch(file_sha256="e" * 64, parser=f"tx_format:{made['id'] + 1}/1"),
            ]
        )
    used = client.get(FORMATS).json()[0]["used"]
    assert used["files"] == 3
    assert used["accounts"] == ["Alex Joint", "Sam Current"]


def test_same_bank_and_header_is_409(client):
    mapping = harbour_mapping(client)
    assert save(client, read("harbour_split.csv"), mapping).status_code == 201
    r = save(client, read("harbour_split.csv"), mapping, bank="harbour")
    assert r.status_code == 409
    assert r.json()["detail"] == "Njord already knows harbour's CSV"
    # The same header written in another case and with other rows is the same format.
    other = b"date,DESCRIPTION,paid in,paid out,balance\n01/12/2026,X,1.00,,1.00\n"
    assert save(client, other, mapping, bank="HARBOUR").status_code == 409


def test_another_bank_may_share_a_header(client):
    mapping = harbour_mapping(client)
    assert save(client, read("harbour_split.csv"), mapping, bank="Harbour").status_code == 201
    assert save(client, read("harbour_split.csv"), mapping, bank="Anchor").status_code == 201
    assert [f["bank"] for f in client.get(FORMATS).json()] == ["Harbour", "Anchor"]


def test_tampered_mapping_is_422(client):
    data = read("harbour_split.csv")
    mapping = harbour_mapping(client)
    for bad in (
        mapping | {"date": "No such column"},
        mapping | {"date_order": "ydm"},
        mapping | {"surprise": 1},
        mapping | {"currency": "ZZZ"},
        {},
    ):
        r = save(client, data, bad)
        assert r.status_code == 422, bad
        assert isinstance(r.json()["detail"], str)
    assert (
        client.post(FORMATS, files=upload(data), data={"bank": "H", "mapping": "nope"}).status_code
        == 422
    )
    assert client.get(FORMATS).json() == []


def test_empty_bank_or_unreadable_file_is_422(client):
    data = read("harbour_split.csv")
    mapping = harbour_mapping(client)
    for bank in ("", "   ", "x" * 121):
        assert save(client, data, mapping, bank=bank).status_code == 422
    assert save(client, b"\x00\x00", mapping).status_code == 422
    assert client.get(FORMATS).json() == []


def test_a_bank_name_of_120_characters_is_kept(client):
    r = save(client, read("harbour_split.csv"), harbour_mapping(client), bank="B" * 120)
    assert r.status_code == 201 and r.json()["bank"] == "B" * 120


def test_formats_need_a_session_and_csrf(anon, client):
    data = read("harbour_split.csv")
    assert anon.get(FORMATS).status_code == 401
    assert anon.post(PREVIEW, files=upload(data)).status_code == 401
    assert (
        anon.post(FORMATS, files=upload(data), data={"bank": "H", "mapping": "{}"}).status_code
        == 401
    )
    assert anon.delete(f"{FORMATS}/1").status_code == 401
    headers = {"X-CSRF-Token": ""}
    for send in (
        lambda: client.post(PREVIEW, files=upload(data), headers=headers),
        lambda: client.post(
            FORMATS, files=upload(data), data={"bank": "H", "mapping": "{}"}, headers=headers
        ),
        lambda: client.delete(f"{FORMATS}/1", headers=headers),
    ):
        assert send().status_code == 403


def test_a_csv_between_one_and_two_megabytes_is_previewed(client):
    line = "01/11/2026," + "x" * 60 + ",-1.00\n"
    data = ("Date,Description,Amount\n" + line * 19_000).encode()
    assert 1_200_000 < len(data) < 2_000_000
    body = preview(client, data).json()
    assert body["row_count"] == 19_000 and len(body["rows"]) == 20


def test_oversized_text_fields_get_a_plain_message(client):
    data = read("harbour_split.csv")
    r = client.post(PREVIEW, files=upload(data), data={"mapping": "{" + " " * 30_000 + "}"})
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)
    r = client.post(FORMATS, files=upload(data), data={"mapping": "{}", "bank": "b" * 500})
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)


def test_a_file_that_is_too_large_is_422(client):
    big = b"Date,Description,Amount\n" + b"x" * (2 * 1024 * 1024 + 10)
    assert preview(client, big).status_code == 422


def test_nothing_from_the_file_is_logged(client, caplog):
    data = (
        b"Date,Description,Amount\n01/11/2026,ZEBRA TRADING LTD,-7777.77\n"
        b"02/11/2026,QUOKKA CAFE,-8888.88\n"
    )
    with caplog.at_level(logging.DEBUG):
        mapping = preview(client, data).json()["mapping"]
        preview(client, data, mapping | {"amount": {"signed": "Nope"}})
        save(client, data, mapping)
        save(client, data, mapping)
        client.get(FORMATS)
    logged = caplog.text
    for secret in ("ZEBRA", "QUOKKA", "7777", "8888"):
        assert secret not in logged


def test_import_batches_remember_their_account_and_file_name(client, app):
    from api_helpers import make_account

    account = make_account(client, name="Sam Current")
    from test_inbox import BARCLAYS_CSV

    csv = BARCLAYS_CSV.encode()
    r = client.post(
        f"/api/imports/transactions/commit?account_id={account['id']}",
        files={"file": ("C:\\Users\\sam\\Downloads\\kite november.csv", csv, "text/csv")},
    )
    assert r.status_code == 200, r.text
    snap = client.post(
        "/api/imports/snapshots/commit",
        files={
            "file": (
                "../" + "x" * 300 + ".csv",
                b"account,as_of,amount\nSam Current,2026-11-30,1000.00\n",
                "text/csv",
            )
        },
    )
    assert snap.status_code == 200, snap.text
    with session_scope(app.state.engine) as s:
        batches = s.scalars(select(ImportBatch).order_by(ImportBatch.id)).all()
        assert [b.account_id for b in batches] == [account["id"], account["id"]]
        assert batches[0].file_name == "kite november.csv"
        assert batches[1].file_name == ("x" * 300 + ".csv")[:255]
        assert all(b.undone_at is None for b in batches)


def test_deleting_an_account_leaves_its_batches_without_one(client, app):
    from api_helpers import make_account
    from test_inbox import BARCLAYS_CSV

    account = make_account(client, name="Sam Current")
    client.post(
        f"/api/imports/transactions/commit?account_id={account['id']}",
        files={"file": ("k.csv", BARCLAYS_CSV.encode(), "text/csv")},
    )
    assert client.delete(f"/api/accounts/{account['id']}").status_code in (200, 204)
    with session_scope(app.state.engine) as s:
        assert [b.account_id for b in s.scalars(select(ImportBatch))] == [None]


def test_an_inbox_import_remembers_the_file_name(client, app):
    from api_helpers import make_account
    from test_inbox import BARCLAYS_STATEMENT, post, target

    account = make_account(client, "Barclays Pay", "current")
    key = target(post(client, "preview", [("jan.pdf", BARCLAYS_STATEMENT)]).json(), "jan.pdf")[
        "key"
    ]
    post(client, "commit", [("jan.pdf", BARCLAYS_STATEMENT)], {key: account["id"]})
    with session_scope(app.state.engine) as s:
        (batch,) = s.scalars(select(ImportBatch)).all()
        assert batch.file_name == "jan.pdf" and batch.account_id == account["id"]


def test_missing_bank_or_mapping_fields_are_plain_422s(client):
    data = read("harbour_split.csv")
    mapping = harbour_mapping(client)
    for r in (
        save(client, data, mapping, bank=""),
        client.post(FORMATS, files=upload(data), data={"mapping": json.dumps(mapping)}),
        client.post(FORMATS, files=upload(data), data={"bank": "Harbour"}),
        client.post(FORMATS, files=upload(data), data={"bank": "Harbour", "mapping": ""}),
    ):
        assert r.status_code == 422, r.text
        assert isinstance(r.json()["detail"], str)
    assert client.get(FORMATS).json() == []


def test_a_file_without_a_row_of_names_is_refused_and_never_stored(client):
    headerless = b"01/11/2026,ZEBRA LTD,-7.00,100.00\n02/11/2026,QUOKKA CAFE,-3.00,97.00\n"
    r = preview(client, headerless)
    assert r.status_code == 422
    assert r.json()["detail"].startswith("this file has no row of column names")
    assert "ZEBRA" not in r.text and "01/11/2026" not in r.text
    mapping = {"date": "Date", "description": ["Description"], "amount": {"signed": "Amount"}}
    assert save(client, headerless, mapping).status_code == 422
    # A header whose cells are amounts or dates, in either decimal style.
    for first in (b"Date,Description,7.00", b'Date,Description,"7,00"', b"Date,2026-11-01,Amount"):
        assert preview(client, first + b"\nx,y,z\n").status_code == 422
    assert client.get(FORMATS).json() == []


def test_names_that_repeat_are_refused(client):
    r = preview(client, b"Date,date,Amount\n01/11/2026,x,-1.00\n")
    assert r.status_code == 422 and r.json()["detail"].startswith("two columns share the name")
    # Empty trailing names are not repeats.
    ok = b"Date,Description,Amount,,\n01/11/2026,x,-1.00,,\n"
    assert preview(client, ok).status_code == 200
