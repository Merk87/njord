import pytest
from api_helpers import make_account

BARCLAYS = (
    "Number,Date,Account,Amount,Subcategory,Memo\r\n"
    ",,,,,\r\n"
    "1,15/11/2026,20-00-00 12345678,-12.50,Groceries,TESCO STORES 1234\r\n"
    "2,16/11/2026,20-00-00 12345678,2500.00,Salary,ACME LTD SALARY\r\n"
    "3,16/11/2026,20-00-00 12345678,-12.50,Groceries,TESCO STORES 1234\r\n"
    "\t,,,,,\r\n"
)
YONDER = (
    "Date/Time of transaction,Description,Amount (GBP),Amount (in Charged Currency),Currency,Category,Debit or Credit,Country\r\n"
    "2026-11-14 18:03:11,Coffee Shop,4.20,4.20,GBP,Eating out,Debit,GBR\r\n"
    "2026-11-15 09:00:00,Card payment received,150.00,150.00,GBP,Payments,Credit,GBR\r\n"
)


def upload(client, path, text, account_id, profile="auto"):
    return client.post(
        f"/api/imports/transactions/{path}?account_id={account_id}&profile={profile}",
        files={"file": ("x.csv", text.encode(), "text/csv")},
    )


def test_barclays_rows_are_parsed_and_blank_rows_skipped(client):
    acct = make_account(client, "Current", "current")
    r = upload(client, "preview", BARCLAYS, acct["id"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["profile"] == "barclays" and body["can_commit"] is True
    assert body["counts"] == {"new": 3, "duplicate": 0, "error": 0}
    amounts = [x["amount_minor"] for x in body["rows"]]
    assert amounts == [-1250, 250000, -1250]
    assert body["rows"][0]["posted_on"] == "2026-11-15"


def test_identical_rows_on_one_day_are_kept_as_separate_transactions(client):
    acct = make_account(client, "Current", "current")
    twice = BARCLAYS + "4,16/11/2026,20-00-00 12345678,-12.50,Groceries,TESCO STORES 1234\r\n"
    upload(client, "commit", twice, acct["id"])
    txs = client.get(f"/api/transactions?account_id={acct['id']}").json()["items"]
    assert (
        len([t for t in txs if t["posted_on"] == "2026-11-16" and t["amount_minor"] == -1250]) == 2
    )


def test_importing_the_same_file_twice_adds_nothing_and_overlaps_add_only_new_rows(client):
    acct = make_account(client, "Current", "current")
    assert upload(client, "commit", BARCLAYS, acct["id"]).status_code == 200
    assert upload(client, "commit", BARCLAYS, acct["id"]).status_code == 200
    assert client.get(f"/api/transactions?account_id={acct['id']}").json()["total"] == 3
    more = BARCLAYS + "5,17/11/2026,20-00-00 12345678,-3.00,Transport,TFL\r\n"
    p = upload(client, "preview", more, acct["id"]).json()
    assert p["counts"] == {"new": 1, "duplicate": 3, "error": 0}
    upload(client, "commit", more, acct["id"])
    assert client.get(f"/api/transactions?account_id={acct['id']}").json()["total"] == 4


def test_yonder_debits_are_negative_and_credits_positive(client):
    card = make_account(client, "Yonder", "credit_card")
    body = upload(client, "preview", YONDER, card["id"]).json()
    assert body["profile"] == "yonder"
    assert [x["amount_minor"] for x in body["rows"]] == [-420, 15000]
    assert [x["category"] for x in body["rows"]] == ["Eating out", "Payments"]
    assert body["rows"][0]["posted_on"] == "2026-11-14"


@pytest.mark.parametrize(
    "line",
    [
        "1,31/02/2026,x,-1.00,c,m",  # impossible date
        "1,15/11/2026,x,abc,c,m",  # not an amount
        "1,15/11/2026,x,1.234,c,m",  # too many decimals
        "1,,x,-1.00,c,m",  # missing date
        "1,15/11/2026,x,-1.00,c,m,extra",  # extra column
    ],
)
def test_bad_rows_block_the_commit_and_are_reported_by_line(client, line):
    acct = make_account(client, "Current", "current")
    text = "Number,Date,Account,Amount,Subcategory,Memo\r\n" + line + "\r\n"
    body = upload(client, "preview", text, acct["id"]).json()
    assert body["can_commit"] is False and body["counts"]["error"] == 1
    assert body["rows"][0]["status"] == "error" and body["rows"][0]["line"] == 2
    assert upload(client, "commit", text, acct["id"]).status_code == 409


def test_unknown_files_and_wrong_profiles_are_refused(client):
    acct = make_account(client, "Current", "current")
    assert upload(client, "preview", "a,b\r\n1,2\r\n", acct["id"]).status_code == 422
    assert upload(client, "preview", BARCLAYS, acct["id"], "yonder").status_code == 422
    assert upload(client, "preview", BARCLAYS, 999).status_code == 422
    assert upload(client, "preview", BARCLAYS, acct["id"], "nope").status_code == 422
    usd = make_account(client, "Dollars", "current", "USD")
    assert upload(client, "preview", YONDER, usd["id"]).status_code == 422  # Yonder amounts are GBP


def test_formula_like_text_is_stored_as_text(client):
    acct = make_account(client, "Current", "current")
    text = (
        'Number,Date,Account,Amount,Subcategory,Memo\r\n1,15/11/2026,x,-1.00,c,=HYPERLINK("x")\r\n'
    )
    upload(client, "commit", text, acct["id"])
    item = client.get(f"/api/transactions?account_id={acct['id']}").json()["items"][0]
    assert item["description"].startswith("=HYPERLINK")


def test_a_row_can_be_excluded_or_recategorised_and_reports_skip_excluded_rows(client):
    acct = make_account(client, "Current", "current")
    upload(client, "commit", BARCLAYS, acct["id"])
    items = client.get(f"/api/transactions?account_id={acct['id']}").json()["items"]
    salary = next(t for t in items if t["amount_minor"] == 250000)
    r = client.put(f"/api/transactions/{salary['id']}", json={"excluded": True, "category": "Pay"})
    assert r.status_code == 200
    report = client.get("/api/reports/spending?months=12&end=2026-11-30").json()
    month = next(m for m in report["months"] if m["month"] == "2026-11")
    assert month["income_minor"] == 0 and month["spending_minor"] == 2500
    cats = {c["category"]: c["spending_minor"] for c in report["categories"]}
    assert cats == {"Groceries": 2500}


def test_the_spending_report_totals_by_month_and_category(client):
    acct = make_account(client, "Current", "current")
    upload(client, "commit", BARCLAYS, acct["id"])
    report = client.get("/api/reports/spending?months=12&end=2026-11-30").json()
    nov = next(m for m in report["months"] if m["month"] == "2026-11")
    assert (nov["income_minor"], nov["spending_minor"], nov["net_minor"]) == (250000, 2500, 247500)


MULTI = (
    "Number,Date,Account,Amount,Subcategory,Memo\r\n"
    "1,15/11/2026,20-00-00 11111111,-10.00,Food,A ONE\r\n"
    "2,16/11/2026,20-00-00 11111111,-20.00,Food,A TWO\r\n"
    "3,16/11/2026,20-00-00 22222222,-5.00,Food,B ONE\r\n"
    "4,16/11/2026,20-00-00 22222222,-10.00,Food,A ONE\r\n"
)


def upload_for(client, path, text, account_id, file_account=None):
    extra = f"&file_account={file_account}" if file_account else ""
    return client.post(
        f"/api/imports/transactions/{path}?account_id={account_id}{extra}",
        files={"file": ("x.csv", text.encode(), "text/csv")},
    )


def test_a_file_holding_several_accounts_must_be_split_by_the_account_column(client):
    a = make_account(client, "Current A", "current")
    b = make_account(client, "Current B", "current")
    pre = upload_for(client, "preview", MULTI, a["id"]).json()
    assert pre["needs_account_choice"] is True and pre["can_commit"] is False
    assert {f["value"]: f["count"] for f in pre["file_accounts"]} == {
        "20-00-00 11111111": 2,
        "20-00-00 22222222": 2,
    }
    assert upload_for(client, "commit", MULTI, a["id"]).status_code == 409
    assert upload_for(client, "commit", MULTI, a["id"], "20-00-00 11111111").status_code == 200
    assert upload_for(client, "commit", MULTI, b["id"], "20-00-00 22222222").status_code == 200
    totals = {x["id"]: client.get(f"/api/transactions?account_id={x['id']}").json() for x in (a, b)}
    assert totals[a["id"]]["total"] == 2 and totals[b["id"]]["total"] == 2
    report = client.get("/api/reports/spending?months=12&end=2026-11-30").json()
    assert next(m for m in report["months"] if m["month"] == "2026-11")["spending_minor"] == 4500


def test_an_account_that_is_not_in_the_file_is_refused(client):
    a = make_account(client, "Current A", "current")
    assert upload_for(client, "preview", MULTI, a["id"], "99-99-99 00000000").status_code == 422


def test_the_same_file_imported_into_two_accounts_keeps_separate_provenance(client):
    a = make_account(client, "Current A", "current")
    b = make_account(client, "Current B", "current")
    one = upload(client, "commit", BARCLAYS, a["id"]).json()
    two = upload(client, "commit", BARCLAYS, b["id"]).json()
    assert one["batch_id"] != two["batch_id"]
    assert client.get(f"/api/transactions?account_id={b['id']}").json()["total"] == 3


# ---- Barclays monthly statement PDF -------------------------------------------------------

from pdf_helpers import statement_pdf  # noqa: E402

STATEMENT_ROWS = [
    ("06 Feb", "Start balance", "", "", "1,000.00"),
    ("07 Feb", "Direct Debit to Gym", "25.00", "", "975.00"),
    ("09 Feb", "Received From Tenant", "", "400.00", "1,375.00"),
    ("05 Mar", "End balance", "", "", "1,375.00"),
]


def upload_pdf(client, path, data, account_id):
    return client.post(
        f"/api/imports/transactions/{path}?account_id={account_id}",
        files={"file": ("statement.pdf", data, "application/pdf")},
    )


def test_a_statement_pdf_previews_signed_rows_and_the_balances(client):
    acct = make_account(client, "Current", "current")
    r = upload_pdf(client, "preview", statement_pdf(STATEMENT_ROWS), acct["id"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["profile"] == "barclays_pdf" and body["can_commit"] is True
    assert [x["amount_minor"] for x in body["rows"]] == [-2500, 40000]
    assert body["statement"] == {
        "period_start": "2026-02-05",
        "period_end": "2026-03-05",
        "start_minor": 100000,
        "end_minor": 137500,
        "currency": "GBP",
        "reconciles": True,  # 1,000.00 - 25.00 + 400.00 = 1,375.00
        "balances_new": 2,  # the closing balance and the day before the period
    }


def test_committing_a_statement_adds_transactions_and_the_end_balance_once(client):
    acct = make_account(client, "Current", "current")
    pdf = statement_pdf(STATEMENT_ROWS)
    assert upload_pdf(client, "commit", pdf, acct["id"]).json()["added"] == 2
    assert upload_pdf(client, "commit", pdf, acct["id"]).json()["added"] == 0
    assert client.get(f"/api/transactions?account_id={acct['id']}").json()["total"] == 2
    snaps = client.get(f"/api/snapshots?account_id={acct['id']}").json()
    # the end balance, and the start balance (the day before the period) so the first month has one
    assert [(s["as_of"], s["amount_minor"]) for s in snaps] == [
        ("2026-03-05", 137500),
        ("2026-02-04", 100000),
    ]


def test_a_statement_whose_balances_do_not_add_up_cannot_be_committed(client):
    acct = make_account(client, "Current", "current")
    bad = [
        *STATEMENT_ROWS[:2],
        ("09 Feb", "Received From Tenant", "", "400.00", "9,999.00"),
        STATEMENT_ROWS[3],
    ]
    body = upload_pdf(client, "preview", statement_pdf(bad), acct["id"]).json()
    assert body["can_commit"] is False and body["counts"]["error"] >= 1
    assert upload_pdf(client, "commit", statement_pdf(bad), acct["id"]).status_code == 409
    assert client.get(f"/api/transactions?account_id={acct['id']}").json()["total"] == 0


def test_a_different_balance_already_recorded_for_that_date_blocks_the_statement(client):
    acct = make_account(client, "Current", "current")
    made = client.post(
        "/api/snapshots", json={"account_id": acct["id"], "as_of": "2026-03-05", "amount": "0.01"}
    )
    assert made.status_code == 201, made.text
    r = upload_pdf(client, "commit", statement_pdf(STATEMENT_ROWS), acct["id"])
    assert r.status_code == 409
    assert client.get(f"/api/transactions?account_id={acct['id']}").json()["total"] == 0


def test_a_pdf_that_is_not_a_statement_is_a_clear_error(client):
    acct = make_account(client, "Current", "current")
    r = upload_pdf(client, "preview", b"%PDF-1.4\nnot really", acct["id"])
    assert r.status_code == 422


def test_barclays_memo_padding_and_tabs_are_collapsed(client):
    acct = make_account(client, "Current", "current")
    padded = (
        "Number,Date,Account,Amount,Subcategory,Memo\r\n"
        "\t0,10/11/2026,20-00-00 12345678,-5.00,Direct Debit,SHOP NAME            \t901 DD\t\r\n"
    )
    row = upload(client, "preview", padded, acct["id"]).json()["rows"][0]
    assert row["description"] == "SHOP NAME 901 DD"


# ---- review fixes: wrong account, overlapping formats, provenance, dates ---------------------


def test_a_statement_for_another_account_number_is_refused_once_the_account_has_one(client):
    acct = make_account(client, "Current", "current")
    assert (
        upload_pdf(client, "commit", statement_pdf(STATEMENT_ROWS), acct["id"]).status_code == 200
    )
    other = statement_pdf(
        [
            ("06 Mar", "Start balance", "", "", "1,375.00"),
            ("05 Apr", "End balance", "", "", "1,375.00"),
        ],
        period="06 Mar 2026 - 05 Apr 2026",
        account="Sort code 99-88-77 • Account number 87654321",
    )
    for path in ("preview", "commit"):
        r = upload_pdf(client, path, other, acct["id"])
        assert r.status_code == 409 and "4321" in r.json()["detail"], r.text
        assert "87654321" not in r.text  # only the last digits are shown
    assert client.get(f"/api/transactions?account_id={acct['id']}").json()["total"] == 2


def test_the_same_account_number_in_a_later_statement_is_accepted(client):
    acct = make_account(client, "Current", "current")
    upload_pdf(client, "commit", statement_pdf(STATEMENT_ROWS), acct["id"])
    later = statement_pdf(
        [
            ("06 Mar", "Start balance", "", "", "1,375.00"),
            ("07 Mar", "Fee", "5.00", "", "1,370.00"),
            ("05 Apr", "End balance", "", "", "1,370.00"),
        ],
        period="06 Mar 2026 - 05 Apr 2026",
    )
    assert upload_pdf(client, "commit", later, acct["id"]).json()["added"] == 1


def test_a_csv_from_another_bank_account_is_refused_once_the_account_has_one(client):
    acct = make_account(client, "Current", "current")
    assert upload(client, "commit", BARCLAYS, acct["id"]).status_code == 200
    other = BARCLAYS.replace("20-00-00 12345678", "20-00-00 99999999")
    assert upload(client, "preview", other, acct["id"]).status_code == 409
    assert upload(client, "commit", other, acct["id"]).status_code == 409


def test_overlap_between_a_csv_and_a_pdf_is_flagged_not_silent(client):
    acct = make_account(client, "Current", "current")
    csv = BARCLAYS_ONE_ROW_FOR_PDF
    assert upload(client, "commit", csv, acct["id"]).status_code == 200
    body = upload_pdf(client, "preview", statement_pdf(STATEMENT_ROWS), acct["id"]).json()
    assert body["can_commit"] is True
    assert any("different kind of file" in w for w in body["warnings"])


BARCLAYS_ONE_ROW_FOR_PDF = (
    "Number,Date,Account,Amount,Subcategory,Memo\r\n"
    "1,07/02/2026,11-22-33 12345678,-25.00,Direct Debit,GYM LTD\r\n"
)


def test_a_statement_row_dated_outside_its_period_is_an_error(client):
    acct = make_account(client, "Current", "current")
    rows = [
        ("06 Feb", "Start balance", "", "", "1,000.00"),
        ("04 Feb", "Direct Debit to Gym", "25.00", "", "975.00"),
        ("05 Mar", "End balance", "", "", "975.00"),
    ]
    body = upload_pdf(client, "preview", statement_pdf(rows), acct["id"]).json()
    assert body["can_commit"] is False and body["counts"]["error"] == 1


def test_the_statement_balance_snapshot_keeps_its_import_provenance(client, app):
    from sqlalchemy import select

    from njord.db import session_scope
    from njord.models import BalanceSnapshot

    acct = make_account(client, "Current", "current")
    upload_pdf(client, "commit", statement_pdf(STATEMENT_ROWS), acct["id"])
    with session_scope(app.state.engine) as s:
        snap = s.scalar(select(BalanceSnapshot).where(BalanceSnapshot.account_id == acct["id"]))
        assert snap.import_batch_id is not None and snap.source == "statement"


# ---- Revolut statement PDF (several currencies in one file) -------------------------------

from pdf_helpers import revolut_pdf  # noqa: E402

_REV_ROWS = [
    ("Jan 29, 2026", "Open banking top-up", "", "300.00", "300.00"),
    ("Feb 10, 2026", "To Someone", "250.00", "", "50.00"),
]
REVOLUT = revolut_pdf(
    [
        {
            "currency": "GBP",
            "symbol": "£",
            "opening": "0.00",
            "closing": "50.00",
            "period": "January 1, 2026 to March 31, 2026",
            "rows": _REV_ROWS,
        },
        {
            "currency": "USD",
            "symbol": "$",
            "opening": "0.00",
            "closing": "900.00",
            "period": "January 1, 2026 to March 31, 2026",
            "rows": [("Mar 5, 2026", "Payment from EMPLOYER", "", "900.00", "900.00")],
        },
    ]
)


def rev(client, path, account_id, file_account=None):
    extra = f"&file_account={file_account}" if file_account else ""
    return client.post(
        f"/api/imports/transactions/{path}?account_id={account_id}{extra}",
        files={"file": ("rev.pdf", REVOLUT, "application/pdf")},
    )


def test_a_revolut_file_with_two_currencies_asks_which_account_it_is_for(client):
    acct = make_account(client, "Revolut GBP", "current")
    body = rev(client, "preview", acct["id"]).json()
    assert body["needs_account_choice"] is True and body["can_commit"] is False
    assert {a["value"] for a in body["file_accounts"]} == {"Revolut GBP", "Revolut USD"}


def test_the_chosen_currency_is_imported_with_its_balances(client):
    acct = make_account(client, "Revolut GBP", "current")
    body = rev(client, "preview", acct["id"], "Revolut%20GBP").json()
    assert body["profile"] == "revolut_pdf" and body["can_commit"] is True
    assert [x["amount_minor"] for x in body["rows"]] == [30_000, -25_000]
    assert rev(client, "commit", acct["id"], "Revolut%20GBP").json()["added"] == 2
    snaps = {
        s["as_of"]: s["amount_minor"]
        for s in client.get(f"/api/snapshots?account_id={acct['id']}").json()
    }
    assert snaps["2026-03-31"] == 5_000 and snaps["2025-12-31"] == 0  # end and start
    assert snaps["2026-01-31"] == 30_000 and snaps["2026-02-28"] == 5_000  # month ends


def test_a_currency_that_does_not_match_the_account_is_refused(client):
    gbp = make_account(client, "Revolut GBP", "current")
    r = rev(client, "preview", gbp["id"], "Revolut%20USD")
    assert r.status_code == 422 and "USD" in r.json()["detail"]
    usd = make_account(client, "Revolut USD", "current", currency="USD")
    assert rev(client, "commit", usd["id"], "Revolut%20USD").json()["added"] == 1


def test_importing_the_same_revolut_file_again_adds_nothing(client):
    acct = make_account(client, "Revolut GBP", "current")
    rev(client, "commit", acct["id"], "Revolut%20GBP")
    assert rev(client, "commit", acct["id"], "Revolut%20GBP").json()["added"] == 0
    assert client.get(f"/api/transactions?account_id={acct['id']}").json()["total"] == 2
