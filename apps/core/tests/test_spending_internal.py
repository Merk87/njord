from api_helpers import make_account


def csv_rows(account, rows):
    head = "Number,Date,Account,Amount,Subcategory,Memo\r\n"
    return head + "".join(
        f"{i},{d},{account},{amt},,{memo}\r\n" for i, (d, amt, memo) in enumerate(rows)
    )


def load(client, acct, ref, rows):
    r = client.post(
        f"/api/imports/transactions/commit?account_id={acct['id']}",
        files={"file": ("x.csv", csv_rows(ref, rows).encode(), "text/csv")},
    )
    assert r.status_code == 200, r.text


def report(client):
    return client.get("/api/reports/spending?months=3&end=2026-11-30").json()


def test_a_transfer_between_two_of_your_accounts_is_neither_income_nor_spending(client):
    a = make_account(client, "Current A", "current")
    b = make_account(client, "Current B", "current")
    load(
        client,
        a,
        "11-11-11 11111111",
        [("10/11/2026", "-500.00", "TO B"), ("12/11/2026", "-20.00", "SHOP")],
    )
    load(
        client,
        b,
        "22-22-22 22222222",
        [("11/11/2026", "500.00", "FROM A"), ("12/11/2026", "1000.00", "SALARY")],
    )
    month = report(client)["months"][-1]
    assert month["income_minor"] == 100_000 and month["spending_minor"] == 2_000
    assert report(client)["internal_count"] == 2 and report(client)["internal_minor"] == 50_000


def test_the_same_amount_far_apart_in_time_is_not_a_pair(client):
    a = make_account(client, "Current A", "current")
    b = make_account(client, "Current B", "current")
    load(client, a, "11-11-11 11111111", [("01/11/2026", "-500.00", "RENT")])
    load(client, b, "22-22-22 22222222", [("20/11/2026", "500.00", "REFUND")])
    month = report(client)["months"][-1]
    assert (month["income_minor"], month["spending_minor"]) == (50_000, 50_000)


def test_a_payment_to_a_household_member_by_name_is_internal(client):
    a = make_account(client, "Current A", "current")
    member = client.get("/api/members").json()[0]["name"]
    load(
        client,
        a,
        "11-11-11 11111111",
        [
            ("10/11/2026", "-300.00", f"BILL PAYMENT TO {member.upper()} SMITH"),
            ("11/11/2026", "-9.00", "COFFEE"),
        ],
    )
    assert report(client)["months"][-1]["spending_minor"] == 900


def test_one_incoming_cannot_pair_with_two_outgoings(client):
    a = make_account(client, "Current A", "current")
    b = make_account(client, "Current B", "current")
    load(
        client,
        a,
        "11-11-11 11111111",
        [("10/11/2026", "-100.00", "ONE"), ("10/11/2026", "-100.00", "TWO")],
    )
    load(client, b, "22-22-22 22222222", [("11/11/2026", "100.00", "IN")])
    month = report(client)["months"][-1]
    assert (month["income_minor"], month["spending_minor"]) == (0, 10_000)  # one pair, one real


def test_transfers_within_one_account_are_never_paired_with_themselves(client):
    a = make_account(client, "Current A", "current")
    load(
        client,
        a,
        "11-11-11 11111111",
        [("10/11/2026", "-100.00", "OUT"), ("10/11/2026", "100.00", "IN")],
    )
    month = report(client)["months"][-1]
    assert (month["income_minor"], month["spending_minor"]) == (10_000, 10_000)


def test_a_deposit_into_your_own_savings_institution_is_saving_not_spending(client):
    a = make_account(client, "Current A", "current")
    make_account(client, "Brightwave", "cash_isa")  # the household holds a Brightwave ISA
    load(
        client,
        a,
        "11-11-11 11111111",
        [
            ("10/11/2026", "-20000.00", "BILL PAYMENT TO BRIGHTWAVE C"),
            ("11/11/2026", "-9.00", "COFFEE"),
        ],
    )
    assert report(client)["months"][-1]["spending_minor"] == 900


def test_generic_words_in_an_institution_name_do_not_hide_real_spending(client):
    a = make_account(client, "Current A", "current")
    make_account(client, "Plain", "savings")  # its institution is "Bank Plain"
    load(
        client, a, "11-11-11 11111111", [("10/11/2026", "-40.00", "DIRECT DEBIT TO SOME BANK LTD")]
    )
    assert report(client)["months"][-1]["spending_minor"] == 4_000


def test_a_pension_provider_is_not_treated_as_own_savings(client):
    a = make_account(client, "Current A", "current")
    make_account(client, "Lumen", "pension")  # the same provider also sells insurance
    load(client, a, "11-11-11 11111111", [("10/11/2026", "-31.00", "DIRECT DEBIT TO LUMEN")])
    assert report(client)["months"][-1]["spending_minor"] == 3_100


def test_leaving_out_one_side_of_a_transfer_does_not_turn_the_other_into_income(client):
    a = make_account(client, "Current A", "current")
    b = make_account(client, "Current B", "current")
    load(client, a, "11-11-11 11111111", [("10/11/2026", "-650.00", "TO B")])
    load(client, b, "22-22-22 22222222", [("11/11/2026", "650.00", "FROM A")])
    sent = next(t for t in client.get("/api/transactions").json()["items"] if t["amount_minor"] < 0)
    assert client.put(f"/api/transactions/{sent['id']}", json={"excluded": True}).status_code == 200
    r = report(client)
    assert sum(m["income_minor"] for m in r["months"]) == 0
    assert sum(m["spending_minor"] for m in r["months"]) == 0
    assert r["internal_count"] == 1  # the side still counted is recognised as a movement


def _spending(client):
    return client.get("/api/reports/spending?months=3&end=2026-11-30").json()


def test_spending_is_grouped_by_who_was_paid_and_income_by_who_paid(client):
    a = make_account(client, "Current A", "current")
    load(
        client,
        a,
        "11-11-11 11111111",
        [
            ("05/10/2026", "-100.00", "Direct Debit to Water Co"),
            ("05/11/2026", "-120.00", "Direct Debit to WATER CO"),
            ("07/11/2026", "-30.00", "Card Purchase Cafe On 07 Nov"),
            ("24/10/2026", "2000.00", "Received From Employer Ltd"),
            ("24/11/2026", "2000.00", "Received From Employer Ltd"),
        ],
    )
    r = _spending(client)
    assert [(p["payee"], p["spending_minor"], p["count"]) for p in r["payees"]] == [
        ("Water Co", 22_000, 2),
        ("Cafe", 3_000, 1),
    ]
    assert [(p["payee"], p["income_minor"], p["count"]) for p in r["sources"]] == [
        ("Employer Ltd", 400_000, 2)
    ]


def test_a_month_is_incomplete_when_an_account_stops_before_its_end(client):
    a = make_account(client, "Current A", "current")
    load(
        client,
        a,
        "11-11-11 11111111",
        [("10/10/2026", "-10.00", "SHOP"), ("12/11/2026", "-10.00", "SHOP")],
    )
    assert _spending(client)["partial_months"] == ["2026-11"]


def test_a_month_that_runs_to_its_end_is_complete(client):
    a = make_account(client, "Current A", "current")
    load(
        client,
        a,
        "11-11-11 11111111",
        [("10/10/2026", "-10.00", "SHOP"), ("29/11/2026", "-10.00", "SHOP")],
    )
    assert _spending(client)["partial_months"] == []


def test_the_typical_month_leaves_out_incomplete_months(client):
    a = make_account(client, "Current A", "current")
    load(
        client,
        a,
        "11-11-11 11111111",
        [
            ("05/09/2026", "-100.00", "SHOP"),
            ("06/09/2026", "1000.00", "PAY IN"),
            ("05/10/2026", "-300.00", "SHOP"),
            ("06/10/2026", "1000.00", "PAY IN"),
            ("12/11/2026", "-50.00", "SHOP"),  # statements stop here: November is incomplete
        ],
    )
    t = _spending(client)["typical"]
    assert (t["months"], t["income_minor"], t["spending_minor"], t["net_minor"]) == (
        2,
        100_000,
        20_000,
        80_000,
    )
    assert t["saving_rate_bp"] == 8_000


def test_a_payment_to_the_sort_code_of_one_of_your_own_accounts_is_a_movement(client):
    a = make_account(client, "Current A", "current")
    b = make_account(client, "Current B", "current")
    load(client, a, "11-11-11 11111111", [("02/11/2026", "-10.00", "SHOP")])
    # nothing arrives in A with this amount, so pairing cannot find it; the sort code can
    load(
        client, b, "22-22-22 22222222", [("05/11/2026", "-77.00", "Transfer to Sort Code 11-11-11")]
    )
    r = report(client)
    assert sum(m["spending_minor"] for m in r["months"]) == 1_000
    assert r["internal_count"] == 1


def test_money_marked_as_an_own_transfer_is_neither_income_nor_spending(client):
    a = make_account(client, "Current A", "current")
    load(
        client,
        a,
        "11-11-11 11111111",
        [
            ("05/11/2026", "500.00", "Received From Paypal"),
            ("06/11/2026", "-20.00", "SHOP"),
            ("07/11/2026", "1000.00", "SALARY"),
        ],
    )
    client.put("/api/categories/rules", json={"payee": "Paypal", "category": "Own transfer"})
    r = report(client)
    assert sum(m["income_minor"] for m in r["months"]) == 100_000
    assert sum(m["spending_minor"] for m in r["months"]) == 2_000
    assert r["internal_count"] == 1
    assert "Own transfer" not in {c["income_minor"] for c in r["income_categories"]}
    assert "Own transfer" not in {c["category"] for c in r["income_categories"]}


def _account_at(client, institution, name, type_):
    inst = (
        next((i for i in client.get("/api/institutions").json() if i["name"] == institution), None)
        or client.post("/api/institutions", json={"name": institution}).json()
    )
    members = client.get("/api/members").json()
    r = client.post(
        "/api/accounts",
        json={
            "institution_id": inst["id"],
            "name": name,
            "type": type_,
            "currency": "GBP",
            "owners": [{"member_id": members[0]["id"], "share_bp": 10000}],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_a_shop_or_firm_that_shares_a_members_first_name_is_still_spending(client):
    a = make_account(client, "Current A", "current")
    load(
        client,
        a,
        "11-11-11 11111111",
        [
            ("05/11/2026", "-12.00", "Card Purchase Alex's Bakery"),
            ("06/11/2026", "-50.00", "Direct Debit to Sam Plumbing Ltd"),
            ("07/11/2026", "-100.00", "Bill Payment to Alex Smith"),  # a person: the member
        ],
    )
    r = report(client)
    assert sum(m["spending_minor"] for m in r["months"]) == 6_200
    assert r["internal_count"] == 1


def test_an_institution_that_also_holds_a_current_account_is_not_a_savings_destination(client):
    main = _account_at(client, "Barclays", "Barclays current", "current")
    _account_at(client, "Barclays", "Barclays savings", "savings")
    _account_at(client, "Brightwave", "Cash ISA", "cash_isa")
    load(
        client,
        main,
        "11-11-11 11111111",
        [
            ("05/11/2026", "-500.00", "Direct Debit to Barclays Mortgage"),
            ("06/11/2026", "-300.00", "Bill Payment to Brightwave Cash ISA"),
        ],
    )
    r = report(client)
    assert sum(m["spending_minor"] for m in r["months"]) == 50_000  # the mortgage is spending
    assert r["internal_count"] == 1  # the ISA deposit is saving, not spending


def test_the_other_side_of_a_transfer_that_names_a_member_is_a_movement_too(client):
    # The credit names the member ("FROM <NAME> ..."), the debit only names the account it went to:
    # both sides are the same movement, so neither is income nor spending.
    member = client.get("/api/members").json()[0]["name"].upper()
    a = make_account(client, "Current A", "current")
    joint = make_account(client, "Joint", "current")
    load(
        client,
        a,
        "11-11-11 11111111",
        [("26/11/2026", "-1400.00", "TRANSFER TO JOINT BILLS"), ("27/11/2026", "-9.00", "COFFEE")],
    )
    load(
        client, joint, "22-22-22 22222222", [("26/11/2026", "1400.00", f"{member} SMITH TRANSFER")]
    )
    month = report(client)["months"][-1]
    assert month["spending_minor"] == 900
    assert month["income_minor"] == 0


def test_a_card_paid_from_an_account_that_names_the_member_is_a_movement_on_both_sides(client):
    member = client.get("/api/members").json()[0]["name"].upper()
    a = make_account(client, "Current A", "current")
    card = make_account(client, "Card", "credit_card")
    load(
        client,
        a,
        "11-11-11 11111111",
        [
            ("03/11/2026", "-194.51", f"PAYMENT TO {member} SMITH"),
            ("05/11/2026", "-12.00", "LUNCH"),
        ],
    )
    load(client, card, "33-33-33 33333333", [("03/11/2026", "194.51", "PAYMENT RECEIVED")])
    month = report(client)["months"][-1]
    assert month["income_minor"] == 0
    assert month["spending_minor"] == 1_200
