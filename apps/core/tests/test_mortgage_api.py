from api_helpers import make_account


def mortgage(client, owed="100000.00"):
    acct = make_account(client, "Home loan", "mortgage")
    client.post(
        "/api/snapshots", json={"account_id": acct["id"], "as_of": "2026-01-01", "amount": owed}
    )
    return acct


def configure(client, acct, day=1, basis="daily"):
    return client.put(f"/api/mortgages/{acct['id']}", json={"payment_day": day, "basis": basis})


def test_only_mortgage_accounts_can_be_configured(client):
    current = make_account(client, "Current", "current")
    assert configure(client, current).status_code == 422


def test_an_unconfigured_mortgage_is_listed_and_asks_for_setup(client):
    acct = mortgage(client)
    row = client.get("/api/mortgages").json()[0]
    assert row["account_id"] == acct["id"] and row["configured"] is False


def test_a_full_schedule_is_computed_from_the_latest_entered_balance(client):
    acct = mortgage(client)
    assert configure(client, acct).status_code == 200
    r = client.post(
        f"/api/mortgages/{acct['id']}/terms",
        json={"effective_from": "2026-01-01", "rate": "3.65", "payment": "£1,000.00"},
    )
    assert r.status_code == 201, r.text
    view = client.get(f"/api/mortgages/{acct['id']}").json()
    first = view["schedule"][0]
    assert first["interest_minor"] == 31_000  # 10,000,000 x 3.65% x 31 / 365 = 1000 a day
    assert first["payment_minor"] == 100_000
    assert first["closing_minor"] == 10_000_000 + 31_000 - 100_000
    assert view["summary"]["current_rate"] == "3.65"
    assert view["summary"]["repaid_on"] is not None
    assert view["summary"]["never_repaid"] is False


def test_overpayments_shorten_the_schedule_and_can_be_removed(client):
    acct = mortgage(client)
    configure(client, acct)
    client.post(
        f"/api/mortgages/{acct['id']}/terms",
        json={"effective_from": "2026-01-01", "rate": "3.65", "payment": "1000.00"},
    )
    base = client.get(f"/api/mortgages/{acct['id']}").json()["summary"]
    r = client.post(
        f"/api/mortgages/{acct['id']}/overpayments",
        json={"on": "2026-03-10", "amount": "20,000.00", "note": "bonus"},
    )
    assert r.status_code == 201
    over = client.get(f"/api/mortgages/{acct['id']}").json()
    assert over["summary"]["repaid_on"] < base["repaid_on"]
    assert over["summary"]["total_interest_minor"] < base["total_interest_minor"]
    assert (
        client.delete(f"/api/mortgages/{acct['id']}/overpayments/{r.json()['id']}").status_code
        == 204
    )
    again = client.get(f"/api/mortgages/{acct['id']}").json()["summary"]
    assert again["repaid_on"] == base["repaid_on"]


def test_drift_between_entered_balances_is_reported(client):
    acct = mortgage(client)
    configure(client, acct)
    client.post(
        f"/api/mortgages/{acct['id']}/terms",
        json={"effective_from": "2026-01-01", "rate": "3.65", "payment": "1000.00"},
    )
    client.post(
        "/api/snapshots",
        json={"account_id": acct["id"], "as_of": "2026-02-01", "amount": "99,000.00"},
    )
    drift = client.get(f"/api/mortgages/{acct['id']}").json()["drift"]
    assert drift[0]["expected_minor"] == 9_931_000
    assert drift[0]["actual_minor"] == 9_900_000
    assert drift[0]["difference_minor"] == -31_000


def test_a_payment_that_does_not_cover_interest_is_warned_about(client):
    acct = mortgage(client)
    configure(client, acct)
    client.post(
        f"/api/mortgages/{acct['id']}/terms",
        json={"effective_from": "2026-01-01", "rate": "10", "payment": "10.00"},
    )
    summary = client.get(f"/api/mortgages/{acct['id']}").json()["summary"]
    assert summary["never_repaid"] is True
    assert any("does not cover" in w for w in summary["warnings"])


def test_input_is_validated(client):
    acct = mortgage(client)
    assert configure(client, acct, day=31).status_code == 422
    assert configure(client, acct, basis="weekly").status_code == 422
    configure(client, acct)
    bad_rate = client.post(
        f"/api/mortgages/{acct['id']}/terms",
        json={"effective_from": "2026-01-01", "rate": "x", "payment": "1.00"},
    )
    assert bad_rate.status_code == 422
    ok = {"effective_from": "2026-01-01", "rate": "3", "payment": "1.00"}
    assert client.post(f"/api/mortgages/{acct['id']}/terms", json=ok).status_code == 201
    assert (
        client.post(f"/api/mortgages/{acct['id']}/terms", json=ok).status_code == 422
    )  # same date
    zero = client.post(
        f"/api/mortgages/{acct['id']}/overpayments", json={"on": "2026-02-01", "amount": "0"}
    )
    assert zero.status_code == 422
    assert client.get("/api/mortgages/999").status_code == 404


def test_writes_need_the_csrf_token(client, anon):
    acct = mortgage(client)
    anon.cookies.update(client.cookies)
    assert (
        anon.put(
            f"/api/mortgages/{acct['id']}", json={"payment_day": 1, "basis": "daily"}
        ).status_code
        == 403
    )


def test_a_rate_above_one_hundred_percent_is_refused(client):
    acct = mortgage(client)
    configure(client, acct)
    r = client.post(
        f"/api/mortgages/{acct['id']}/terms",
        json={"effective_from": "2026-01-01", "rate": "100.0001", "payment": "1.00"},
    )
    assert r.status_code == 422


def test_a_balance_dated_in_the_future_does_not_become_the_anchor(client):
    from datetime import date, timedelta

    acct = mortgage(client)
    configure(client, acct)
    client.post(
        f"/api/mortgages/{acct['id']}/terms",
        json={"effective_from": "2026-01-01", "rate": "3", "payment": "500.00"},
    )
    future = (date.today() + timedelta(days=70)).isoformat()
    client.post(
        "/api/snapshots", json={"account_id": acct["id"], "as_of": future, "amount": "90000.00"}
    )
    assert client.get(f"/api/mortgages/{acct['id']}").status_code == 200
    assert client.get("/api/forecast?months=3").status_code == 200
    assert client.get(f"/api/mortgages/{acct['id']}").json()["anchor"]["as_of"] == "2026-01-01"


# ---- import from a mortgage summary PDF ------------------------------------------------------

from pdf_helpers import make_pdf  # noqa: E402


def _pdf(*texts):
    return make_pdf([[(58, 780 - 14 * i, t) for i, t in enumerate(texts)]])


BARCLAYS_PDF = _pdf(
    "Today: Mon Nov 30 09:51:41 GMT 2026",
    "Mortgage Summary",
    "Mortgage balance \xa3400,000.50",
    "Monthly payment \xa32,000.25",
    "Current interest rate 3.95%",
    "Interest charged Daily",
    "15/11/2026 Instalment due \xa32,000.25",
    "15/10/2026 Instalment due \xa32,000.25",
)
LLOYDS_PDF = _pdf(
    "Lloyds Bank - View Product Details",
    "\xa3 250,000.10 as at 29 Nov 2026",
    "\xa31,500.00 Current monthly payment",
    "Next payment due on 8th",
    "INTEREST RATE AS AT 29 NOV 2026 4.50%",
    "09 Nov 26 Direct Debit 1500.00 250000.10",
    "31 Oct 26 Interest 900.10 251500.10",
    "08 Oct 26 Direct Debit 1550.00 250600.00",
)


def upload_pdf(client, acct, path, data):
    return client.post(
        f"/api/mortgages/{acct['id']}/import/{path}",
        files={"file": ("m.pdf", data, "application/pdf")},
    )


def test_a_barclays_summary_previews_then_sets_up_the_mortgage(client):
    acct = make_account(client, "Home mortgage", "mortgage")
    pre = upload_pdf(client, acct, "preview", BARCLAYS_PDF).json()
    assert pre["lender"] == "barclays" and pre["can_commit"] is True
    assert (pre["balance_minor"], pre["payment_minor"], pre["rate"]) == (
        40_000_050,
        200_025,
        "3.95",
    )
    assert pre["configure"] == {"payment_day": 15, "basis": "daily"}
    assert upload_pdf(client, acct, "commit", BARCLAYS_PDF).status_code == 200
    view = client.get(f"/api/mortgages/{acct['id']}").json()
    assert view["configured"] is True and view["payment_day"] == 15
    assert view["anchor"]["balance_minor"] == 40_000_050
    assert view["summary"]["current_rate"] == "3.95" and view["schedule"]


def test_importing_the_same_summary_again_changes_nothing(client):
    acct = make_account(client, "Home mortgage", "mortgage")
    upload_pdf(client, acct, "commit", BARCLAYS_PDF)
    again = upload_pdf(client, acct, "commit", BARCLAYS_PDF)
    assert again.status_code == 200
    assert len(client.get(f"/api/snapshots?account_id={acct['id']}").json()) == 1
    assert len(client.get(f"/api/mortgages/{acct['id']}").json()["terms"]) == 1


def test_a_lloyds_page_loads_every_dated_balance_and_the_payment_changes(client):
    acct = make_account(client, "Second property", "mortgage")
    pre = upload_pdf(client, acct, "preview", LLOYDS_PDF).json()
    assert pre["configure"] == {
        "payment_day": 8,
        "basis": "month_end",
    }  # Lloyds capitalises monthly
    assert len(pre["new_snapshots"]) == 4  # 8 Oct, 31 Oct, 9 Nov and the page date
    assert [t["payment_minor"] for t in pre["terms"]] == [155_000, 150_000]
    upload_pdf(client, acct, "commit", LLOYDS_PDF)
    assert len(client.get(f"/api/snapshots?account_id={acct['id']}").json()) == 4
    terms = client.get(f"/api/mortgages/{acct['id']}").json()["terms"]
    assert [t["effective_from"] for t in terms] == ["2026-10-08", "2026-11-09"]


def test_a_different_balance_already_stored_blocks_the_whole_import(client):
    acct = make_account(client, "Home mortgage", "mortgage")
    client.post(
        "/api/snapshots", json={"account_id": acct["id"], "as_of": "2026-11-30", "amount": "1.00"}
    )
    pre = upload_pdf(client, acct, "preview", BARCLAYS_PDF).json()
    assert pre["can_commit"] is False and pre["conflicts"]
    assert upload_pdf(client, acct, "commit", BARCLAYS_PDF).status_code == 409
    assert client.get(f"/api/mortgages/{acct['id']}").json()["configured"] is False


def test_an_existing_setup_is_left_alone(client):
    acct = make_account(client, "Home mortgage", "mortgage")
    configure(client, acct, day=3, basis="monthly")
    upload_pdf(client, acct, "commit", BARCLAYS_PDF)
    view = client.get(f"/api/mortgages/{acct['id']}").json()
    assert (view["payment_day"], view["basis"]) == (3, "monthly")


def test_only_a_mortgage_account_accepts_a_mortgage_pdf(client):
    current = make_account(client, "Current", "current")
    assert upload_pdf(client, current, "preview", BARCLAYS_PDF).status_code == 422


def test_a_pdf_that_is_not_a_mortgage_summary_is_refused(client):
    acct = make_account(client, "Home mortgage", "mortgage")
    assert upload_pdf(client, acct, "preview", _pdf("Hello")).status_code == 422


def test_terms_the_owner_entered_are_never_silently_replaced(client):
    acct = make_account(client, "Second property", "mortgage")
    configure(client, acct, day=8)
    client.post(
        f"/api/mortgages/{acct['id']}/terms",
        json={"effective_from": "2026-01-01", "rate": "4.9", "payment": "1,400.00"},
    )
    pre = upload_pdf(client, acct, "preview", LLOYDS_PDF).json()
    assert pre["can_commit"] is False
    assert any("rate or payment" in c for c in pre["conflicts"])
    assert upload_pdf(client, acct, "commit", LLOYDS_PDF).status_code == 409
    assert len(client.get(f"/api/mortgages/{acct['id']}").json()["terms"]) == 1


def test_the_plan_lists_the_dates_and_the_basis_it_will_set(client):
    acct = make_account(client, "Second property", "mortgage")
    pre = upload_pdf(client, acct, "preview", LLOYDS_PDF).json()
    assert pre["configure"]["basis"] == "month_end"
    assert [t["effective_from"] for t in pre["terms"]] == ["2026-10-08", "2026-11-09"]
