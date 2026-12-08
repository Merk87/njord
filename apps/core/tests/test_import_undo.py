"""Undoing an import: the payments and balances go, the batch stays marked undone, and the same
file can be imported again."""

import json
from pathlib import Path

from api_helpers import audit_actions, make_account
from sqlalchemy import select

from njord.db import session_scope
from njord.models import AuditEvent, BalanceSnapshot, BankTransaction, ImportBatch

BARCLAYS = (
    "Number,Date,Account,Amount,Subcategory,Memo\r\n"
    "1,15/11/2026,20-00-00 12345678,-12.50,Groceries,TESCO STORES 1234\r\n"
    "2,16/11/2026,20-00-00 12345678,2500.00,Salary,ACME LTD SALARY\r\n"
    "3,16/11/2026,20-00-00 12345678,-12.50,Groceries,TESCO STORES 1234\r\n"
)
OTHER = (
    "Number,Date,Account,Amount,Subcategory,Memo\r\n"
    "1,20/12/2026,20-00-00 12345678,-4.00,Transport,TFL\r\n"
)
SNAPSHOTS = Path(__file__).parent / "fixtures" / "synthetic" / "snapshots_ok.csv"


def import_csv(client, text, account_id, name="statement.csv"):
    r = client.post(
        f"/api/imports/transactions/commit?account_id={account_id}",
        files={"file": (name, text.encode(), "text/csv")},
    )
    assert r.status_code == 200, r.text
    return r.json()


def import_balances(client, data=None):
    r = client.post(
        "/api/imports/snapshots/commit",
        files={"file": ("balances.csv", data or SNAPSHOTS.read_bytes(), "text/csv")},
    )
    assert r.status_code == 200, r.text
    return r.json()


def total(client, account_id):
    return client.get(f"/api/transactions?account_id={account_id}").json()["total"]


def counts(app):
    with session_scope(app.state.engine) as s:
        return (
            len(s.scalars(select(BankTransaction)).all()),
            len(s.scalars(select(BalanceSnapshot)).all()),
        )


def test_undo_removes_the_batch_payments_and_balances(client, app):
    acct = make_account(client, "Alex Current")
    batch = import_csv(client, BARCLAYS, acct["id"])["batch_id"]
    assert total(client, acct["id"]) == 3
    r = client.delete(f"/api/imports/{batch}")
    assert r.status_code == 200, r.text
    assert r.json() == {"transactions": 3, "balances": 0}
    assert total(client, acct["id"]) == 0
    with session_scope(app.state.engine) as s:
        kept = s.get(ImportBatch, batch)
        assert kept.status == "undone" and kept.undone_at is not None
        assert kept.account_id == acct["id"]
        assert kept.file_sha256.startswith(f"undone:{batch}:") and len(kept.file_sha256) == 64
        event = s.scalars(select(AuditEvent).where(AuditEvent.action == "import.undo")).one()
        assert event.target == f"import_batch:{batch}"
        assert json.loads(event.detail_json) == {
            "batch": batch,
            "transactions": 3,
            "balances": 0,
            "accounts": [acct["id"]],
        }


def test_undo_removes_balances_too(client, app):
    make_account(client, "Alex Current")
    batch = import_balances(client, b"account,as_of,amount\nAlex Current,2026-01-31,100.00\n")[
        "batch_id"
    ]
    assert counts(app) == (0, 1)
    r = client.delete(f"/api/imports/{batch}")
    assert r.json() == {"transactions": 0, "balances": 1}
    assert counts(app) == (0, 0)


def test_undo_then_import_the_same_file_again(client, app):
    acct = make_account(client, "Alex Current")
    first = import_csv(client, BARCLAYS, acct["id"])["batch_id"]
    assert client.delete(f"/api/imports/{first}").status_code == 200
    again = client.post(
        f"/api/imports/transactions/preview?account_id={acct['id']}",
        files={"file": ("x.csv", BARCLAYS.encode(), "text/csv")},
    ).json()
    assert again["counts"] == {"new": 3, "duplicate": 0, "error": 0}
    second = import_csv(client, BARCLAYS, acct["id"])["batch_id"]
    assert second != first
    assert total(client, acct["id"]) == 3
    listed = client.get(f"/api/accounts/{acct['id']}/imports").json()
    assert [(i["batch_id"], i["undone_at"] is None) for i in listed] == [
        (second, True),
        (first, False),
    ]


def test_a_balances_file_comes_back_after_undo(client, app):
    for name, currency in (("Alex Current", "GBP"), ("Sam USD", "USD")):
        make_account(client, name, currency=currency)
    make_account(client, "Joint Savings, Premier", "savings")
    batch = import_balances(client)["batch_id"]
    n = counts(app)[1]
    assert n == 3
    assert client.delete(f"/api/imports/{batch}").json() == {"transactions": 0, "balances": 3}
    assert counts(app)[1] == 0
    again = import_balances(client)
    assert again["batch_id"] != batch and counts(app)[1] == 3


def test_imports_listed_newest_first_with_counts(client, app):
    acct = make_account(client, "Alex Current")
    first = import_csv(client, BARCLAYS, acct["id"], "november.csv")["batch_id"]
    second = import_csv(client, OTHER, acct["id"], "december.csv")["batch_id"]
    r = client.get(f"/api/accounts/{acct['id']}/imports")
    assert r.status_code == 200
    body = r.json()
    assert [i["batch_id"] for i in body] == [second, first]
    assert body[0]["kind"] == "Barclays CSV" and body[0]["file_name"] == "december.csv"
    assert body[0]["transactions"] == 1 and body[0]["balances"] == 0
    assert (body[0]["period_start"], body[0]["period_end"]) == ("2026-12-20", "2026-12-20")
    assert body[1]["transactions"] == 3
    assert (body[1]["period_start"], body[1]["period_end"]) == ("2026-11-15", "2026-11-16")
    assert body[1]["undone_at"] is None and body[1]["created_at"]
    assert set(body[1]) == {
        "batch_id",
        "created_at",
        "kind",
        "period_start",
        "period_end",
        "transactions",
        "balances",
        "undone_at",
        "file_name",
        "accounts",
    }
    assert body[1]["accounts"] == ["Alex Current"]


def test_an_undone_import_is_listed_with_what_it_removed(client):
    acct = make_account(client, "Alex Current")
    batch = import_csv(client, BARCLAYS, acct["id"], "november.csv")["batch_id"]
    client.delete(f"/api/imports/{batch}")
    (item,) = client.get(f"/api/accounts/{acct['id']}/imports").json()
    assert item["batch_id"] == batch and item["undone_at"] is not None
    assert item["transactions"] == 3 and item["balances"] == 0
    assert item["period_start"] is None and item["file_name"] == "november.csv"


def test_a_balances_import_lists_its_balances_and_period(client):
    acct = make_account(client, "Alex Current")
    import_balances(
        client,
        b"account,as_of,amount\nAlex Current,2026-01-31,100.00\nAlex Current,2026-02-28,90.00\n",
    )
    (item,) = client.get(f"/api/accounts/{acct['id']}/imports").json()
    assert item["kind"] == "Balances CSV"
    assert (item["transactions"], item["balances"]) == (0, 2)
    assert (item["period_start"], item["period_end"]) == ("2026-01-31", "2026-02-28")


def test_listing_an_unknown_account_is_404(client):
    assert client.get("/api/accounts/9999/imports").status_code == 404


def test_listing_needs_a_session(anon):
    assert anon.get("/api/accounts/1/imports").status_code == 401


def test_undo_unknown_batch_is_404(client):
    r = client.delete("/api/imports/9999")
    assert r.status_code == 404 and r.json() == {"detail": "No such import"}


def test_undo_twice_is_409(client):
    acct = make_account(client, "Alex Current")
    batch = import_csv(client, BARCLAYS, acct["id"])["batch_id"]
    assert client.delete(f"/api/imports/{batch}").status_code == 200
    r = client.delete(f"/api/imports/{batch}")
    assert r.status_code == 409 and r.json() == {"detail": "This import was already undone"}
    assert audit_actions(client.app).count("import.undo") == 1


def test_undo_needs_csrf(client):
    acct = make_account(client, "Alex Current")
    batch = import_csv(client, BARCLAYS, acct["id"])["batch_id"]
    del client.headers["X-CSRF-Token"]
    assert client.delete(f"/api/imports/{batch}").status_code == 403
    assert total(client, acct["id"]) == 3


def test_other_imports_untouched(client, app):
    acct = make_account(client, "Alex Current")
    other = make_account(client, "Sam Current")
    first = import_csv(client, BARCLAYS, acct["id"])["batch_id"]
    kept = import_csv(client, OTHER, acct["id"])["batch_id"]
    elsewhere = import_csv(client, BARCLAYS, other["id"])["batch_id"]
    client.delete(f"/api/imports/{first}")
    assert total(client, acct["id"]) == 1 and total(client, other["id"]) == 3
    assert client.get(f"/api/accounts/{other['id']}/imports").json()[0]["batch_id"] == elsewhere
    with session_scope(app.state.engine) as s:
        assert s.get(ImportBatch, kept).status == "committed"
        assert s.get(ImportBatch, elsewhere).status == "committed"


def test_kind_follows_the_parser(client, app):
    # The one place a test builds batches directly: Task 3b's parser is not written by an import yet.
    from njord.models import ImportFormat

    acct = make_account(client, "Alex Current")
    with session_scope(app.state.engine) as s:
        fmt = ImportFormat(
            bank="Harbour", header_key="k" * 64, header="[]", mapping="{}", created_by=None
        )
        s.add(fmt)
        s.flush()
        parsers = [
            f"tx_format:{fmt.id}/1",
            "tx_format:9999/1",
            "tx_barclays_pdf/1",
            "tx_revolut_pdf/1",
            "tx_yonder/1",
            "demo/1",
        ]
        for i, parser in enumerate(parsers):
            s.add(ImportBatch(file_sha256=f"{i:064d}", parser=parser, account_id=acct["id"]))
    kinds = {i["kind"] for i in client.get(f"/api/accounts/{acct['id']}/imports").json()}
    assert kinds == {
        "Harbour CSV",
        "CSV",
        "Barclays statement",
        "Revolut statement",
        "Yonder CSV",
        "Import",
    }


def three_accounts(client):
    made = {}
    for name, currency, type_ in (
        ("Alex Current", "GBP", "current"),
        ("Joint Savings, Premier", "GBP", "savings"),
        ("Sam USD", "USD", "current"),
    ):
        made[name] = make_account(client, name, type_, currency)["id"]
    return made


def test_a_balances_file_of_several_accounts_is_listed_under_each(client, app):
    ids = three_accounts(client)
    batch = import_balances(client)["batch_id"]
    with session_scope(app.state.engine) as s:
        assert s.get(ImportBatch, batch).account_id is None
    names = ["Alex Current", "Joint Savings, Premier", "Sam USD"]
    for account_id in ids.values():
        (item,) = client.get(f"/api/accounts/{account_id}/imports").json()
        assert item["batch_id"] == batch and item["kind"] == "Balances CSV"
        assert item["accounts"] == names
        assert (item["transactions"], item["balances"]) == (0, 3)
        assert item["file_name"] == "balances.csv"


def test_undoing_a_several_account_file_from_one_account_removes_all_its_balances(client, app):
    ids = three_accounts(client)
    batch = import_balances(client)["batch_id"]
    other = make_account(client, "Unrelated")
    assert client.get(f"/api/accounts/{other['id']}/imports").json() == []
    assert client.delete(f"/api/imports/{batch}").json() == {"transactions": 0, "balances": 3}
    assert counts(app) == (0, 0)
    for account_id in ids.values():
        (item,) = client.get(f"/api/accounts/{account_id}/imports").json()
        assert item["undone_at"] is not None and item["balances"] == 3
        assert item["accounts"] == ["Alex Current", "Joint Savings, Premier", "Sam USD"]
