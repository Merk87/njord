import json

from api_helpers import audit_actions, make_account
from pdf_helpers import make_pdf, revolut_pdf, statement_pdf
from sqlalchemy import delete

from njord.db import session_scope
from njord.models import HouseholdMember, User

STATEMENT_ROWS = [
    ("06 Feb", "Start balance", "", "", "1,000.00"),
    ("07 Feb", "Direct Debit to Gym", "25.00", "", "975.00"),
    ("05 Mar", "End balance", "", "", "975.00"),
]
BARCLAYS_STATEMENT = statement_pdf(STATEMENT_ROWS)
REVOLUT = revolut_pdf(
    [
        {
            "currency": "GBP",
            "symbol": "£",
            "opening": "0.00",
            "closing": "50.00",
            "period": "January 1, 2026 to March 31, 2026",
            "rows": [("Jan 29, 2026", "Top-up", "", "50.00", "50.00")],
        },
        {
            "currency": "USD",
            "symbol": "$",
            "opening": "0.00",
            "closing": "90.00",
            "period": "January 1, 2026 to March 31, 2026",
            "rows": [("Mar 5, 2026", "Payment from X", "", "90.00", "90.00")],
        },
    ]
)
MORTGAGE = make_pdf(
    [
        [
            (58, 780 - 14 * i, t)
            for i, t in enumerate(
                [
                    "Today: Mon Nov 30 09:51:41 GMT 2026",
                    "Mortgage Summary",
                    "Mortgage balance \xa3400,000.50",
                    "Monthly payment \xa32,000.25",
                    "Current interest rate 3.95%",
                    "Interest charged Daily",
                    "15/11/2026 Instalment due \xa32,000.25",
                ]
            )
        ]
    ]
)
YONDER = (
    "Date/Time of transaction,Description,Amount (GBP),Amount (in Charged Currency),Currency,Category,Debit or Credit,Country\r\n"
    "2026-11-14 18:03:11,Coffee Shop,4.20,4.20,GBP,Eating out,Debit,GBR\r\n"
)
BARCLAYS_CSV = (
    "Number,Date,Account,Amount,Subcategory,Memo\r\n"
    "1,15/11/2026,20-00-00 12345678,-12.50,Groceries,TESCO\r\n"
)


def post(client, path, files, assignments=None):
    data = {"assignments": json.dumps(assignments or {})}
    multipart = [("files", (name, content, "application/octet-stream")) for name, content in files]
    return client.post(f"/api/inbox/{path}", files=multipart, data=data)


def target(body, name):
    return next(t for f in body["files"] if f["name"] == name for t in f["targets"])


def one_person(app):
    """Make it a household of one (Alex), where today's shortcuts still choose an account."""
    with session_scope(app.state.engine) as s:
        sam = s.query(User).filter_by(username="sam").one().member_id
        s.execute(delete(User).where(User.member_id == sam))
        s.execute(delete(HouseholdMember).where(HouseholdMember.id == sam))


def test_a_barclays_statement_for_an_unknown_account_asks_which_one(client):
    a = make_account(client, "Barclays Pay", "current")
    make_account(client, "Monzo", "current")
    body = post(client, "preview", [("jan.pdf", BARCLAYS_STATEMENT)]).json()
    t = target(body, "jan.pdf")
    assert t["account_id"] is None and t["kind"] == "Barclays statement"
    assert [c["id"] for c in t["choices"]][0] == a["id"]  # every account, the bank's first
    assert len(t["choices"]) == 2


def test_an_assignment_imports_it_and_the_next_file_finds_its_account_alone(client):
    a = make_account(client, "Barclays Pay", "current")
    first = post(client, "preview", [("jan.pdf", BARCLAYS_STATEMENT)]).json()
    key = target(first, "jan.pdf")["key"]
    done = post(client, "commit", [("jan.pdf", BARCLAYS_STATEMENT)], {key: a["id"]}).json()
    assert target(done, "jan.pdf")["result"]["status"] == "imported"
    assert client.get(f"/api/transactions?account_id={a['id']}").json()["total"] == 1
    again = target(post(client, "preview", [("jan.pdf", BARCLAYS_STATEMENT)]).json(), "jan.pdf")
    assert again["account_id"] == a["id"] and again["summary"]["duplicate"] == 1


def test_a_revolut_statement_is_split_by_currency_onto_the_matching_accounts(app, client):
    one_person(app)
    gbp = make_account(client, "Revolut GBP", "current")
    usd = make_account(client, "Revolut USD", "current", currency="USD")
    body = post(client, "preview", [("rev.pdf", REVOLUT)]).json()
    targets = {t["file_account"]: t for f in body["files"] for t in f["targets"]}
    assert targets["Revolut GBP"]["account_id"] == gbp["id"]
    assert targets["Revolut USD"]["account_id"] == usd["id"]


def test_a_mortgage_summary_goes_to_the_mortgage_at_that_lender(client):
    other = make_account(client, "Lloyds Home", "mortgage")
    home = make_account(client, "Barclays Home", "mortgage")
    t = target(post(client, "preview", [("m.pdf", MORTGAGE)]).json(), "m.pdf")
    assert (
        t["kind"] == "Mortgage summary"
        and t["account_id"] == home["id"]
        and other["id"] != home["id"]
    )
    assert t["summary"]["new"] == 1


def test_a_mortgage_summary_imported_from_the_inbox_is_audited_like_one_from_its_page(app, client):
    make_account(client, "Barclays Home", "mortgage")
    done = post(client, "commit", [("m.pdf", MORTGAGE)]).json()
    assert target(done, "m.pdf")["result"]["added"] == 1
    assert "mortgage.import" in audit_actions(app)


def test_a_yonder_csv_goes_to_the_yonder_card_and_a_barclays_csv_to_its_account(app, client):
    one_person(app)
    card = make_account(client, "Yonder card", "credit_card")
    pay = make_account(client, "Barclays Pay", "current")
    body = post(
        client, "preview", [("y.csv", YONDER.encode()), ("b.csv", BARCLAYS_CSV.encode())]
    ).json()
    assert target(body, "y.csv")["account_id"] == card["id"]
    assert target(body, "b.csv")["account_id"] is None  # a first CSV from an unknown bank account
    key = target(body, "b.csv")["key"]
    done = post(
        client,
        "commit",
        [("y.csv", YONDER.encode()), ("b.csv", BARCLAYS_CSV.encode())],
        {key: pay["id"]},
    ).json()
    assert target(done, "y.csv")["result"]["status"] == "imported"
    assert target(done, "b.csv")["result"]["added"] == 1


def test_one_bad_file_does_not_stop_the_others(client):
    card = make_account(client, "Yonder card", "credit_card")
    body = post(
        client,
        "commit",
        [("broken.pdf", b"%PDF-1.4 nonsense"), ("y.csv", YONDER.encode())],
        {"y.csv::": card["id"]},
    ).json()
    bad = next(f for f in body["files"] if f["name"] == "broken.pdf")
    assert bad["error"] and bad["targets"] == []
    assert target(body, "y.csv")["result"]["status"] == "imported"
    assert client.get(f"/api/transactions?account_id={card['id']}").json()["total"] == 1


def test_something_that_is_not_a_bank_file_is_refused_politely(client):
    body = post(client, "preview", [("notes.txt", b"hello")]).json()
    assert "not a" in body["files"][0]["error"].lower()


def test_a_target_without_an_account_is_left_alone_on_commit(client):
    make_account(client, "Barclays Pay", "current")
    body = post(client, "commit", [("jan.pdf", BARCLAYS_STATEMENT)]).json()
    assert target(body, "jan.pdf")["result"]["status"] == "needs account"


def test_too_many_files_are_refused(client):
    files = [(f"f{i}.csv", YONDER.encode()) for i in range(101)]
    assert post(client, "preview", files).status_code == 422


# --- what the statement says, for the close-the-month screen ----------------------------------


def test_a_statement_summary_gives_its_period_closing_balance_and_that_it_adds_up(client):
    a = make_account(client, "Barclays Pay", "current")
    key = target(post(client, "preview", [("jan.pdf", BARCLAYS_STATEMENT)]).json(), "jan.pdf")[
        "key"
    ]
    t = target(
        post(client, "preview", [("jan.pdf", BARCLAYS_STATEMENT)], {key: a["id"]}).json(), "jan.pdf"
    )
    s = t["summary"]
    assert s["detail"] == "2026-02-05 to 2026-03-05"  # unchanged
    assert (s["period_start"], s["period_end"]) == ("2026-02-05", "2026-03-05")
    assert (s["end_minor"], s["currency"]) == (97_500, "GBP")
    assert s["matches"] is True
    assert s["balances_new"] == 2  # the closing balance and the opening one (4 February)
    done = target(
        post(client, "commit", [("jan.pdf", BARCLAYS_STATEMENT)], {key: a["id"]}).json(), "jan.pdf"
    )
    assert done["summary"]["balances_new"] == 2 and done["result"]["status"] == "imported"
    again = target(post(client, "preview", [("jan.pdf", BARCLAYS_STATEMENT)]).json(), "jan.pdf")
    assert again["summary"]["balances_new"] == 0  # both are recorded now


def test_a_statement_whose_rows_do_not_add_up_says_so(client):
    a = make_account(client, "Barclays Pay", "current")
    rows = [*STATEMENT_ROWS[:2], ("05 Mar", "End balance", "", "", "900.00")]
    data = statement_pdf(rows)
    key = target(post(client, "preview", [("x.pdf", data)]).json(), "x.pdf")["key"]
    s = target(post(client, "preview", [("x.pdf", data)], {key: a["id"]}).json(), "x.pdf")[
        "summary"
    ]
    assert s["matches"] is False and s["end_minor"] == 90_000 and s["can_commit"] is False


def test_a_csv_export_has_no_statement_figures(client):
    card = make_account(client, "Yonder card", "credit_card")
    answer = {"y.csv::": card["id"]}
    body = post(client, "preview", [("y.csv", YONDER.encode())], answer).json()
    s = target(body, "y.csv")["summary"]
    assert s["new"] == 1
    assert [s[k] for k in ("period_start", "period_end", "end_minor", "currency", "matches")] == [
        None
    ] * 5
    assert s["balances_new"] == 0


def test_a_mortgage_summary_gives_its_balance_and_the_balances_it_would_add(client):
    make_account(client, "Barclays Home", "mortgage")
    s = target(post(client, "preview", [("m.pdf", MORTGAGE)]).json(), "m.pdf")["summary"]
    assert s["period_end"] == "2026-11-30" and s["period_start"] <= s["period_end"]
    assert (s["end_minor"], s["currency"]) == (40_000_050, "GBP")
    assert s["matches"] is None  # no payments to check
    assert s["balances_new"] == s["new"] == 1
