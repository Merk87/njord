from api_helpers import make_account


def csv_rows(account, rows):
    head = "Number,Date,Account,Amount,Subcategory,Memo\r\n"
    return head + "".join(
        f"{i},{d},{account},{amt},{cat},{memo}\r\n" for i, (d, amt, cat, memo) in enumerate(rows)
    )


def load(client, acct, ref, rows):
    r = client.post(
        f"/api/imports/transactions/commit?account_id={acct['id']}",
        files={"file": ("x.csv", csv_rows(ref, rows).encode(), "text/csv")},
    )
    assert r.status_code == 200, r.text


def household(client):
    a = make_account(client, "Current A", "current")
    b = make_account(client, "Current B", "current")
    load(
        client,
        a,
        "11-11-11 11111111",
        [
            ("05/10/2026", "-70.00", "", "Direct Debit to Thames Water"),
            ("05/11/2026", "-70.00", "", "Direct Debit to Thames Water"),
            ("06/11/2026", "-40.00", "", "Direct Debit to Odd Shop Ltd"),
            ("07/11/2026", "-25.00", "Eating Out", "Direct Debit to Cafe Ltd"),
            ("06/10/2026", "1800.00", "", "Received From A Tenant"),
            ("10/11/2026", "-500.00", "", "Transfer to Sort Code 22-22-22"),
        ],
    )
    load(client, b, "22-22-22 22222222", [("10/11/2026", "500.00", "", "Transfer from A")])
    return a, b


def suggestions(client):
    r = client.get("/api/categories/suggestions")
    assert r.status_code == 200, r.text
    return r.json()


def test_uncategorised_payees_are_listed_with_a_guess_for_the_familiar_ones(client):
    household(client)
    rows = {(s["payee"], s["direction"]): s for s in suggestions(client)["payees"]}
    water = rows[("Thames Water", "out")]
    assert (water["count"], water["total_minor"], water["suggestion"]) == (2, 14_000, "Bills")
    assert rows[("Odd Shop Ltd", "out")]["suggestion"] is None
    assert rows[("A Tenant", "in")]["total_minor"] == 180_000
    assert ("Cafe Ltd", "out") not in rows  # already has a category
    assert not any("Sort Code" in p or "Transfer from" in p for p, _ in rows)  # own transfers


def test_naming_a_category_for_a_payee_fills_every_uncategorised_payment_of_it(client):
    household(client)
    r = client.put("/api/categories/rules", json={"payee": "Thames Water", "category": "Bills"})
    assert r.status_code == 200 and r.json()["updated"] == 2
    left = {(s["payee"], s["direction"]) for s in suggestions(client)["payees"]}
    assert ("Thames Water", "out") not in left
    report = client.get("/api/reports/spending?months=3&end=2026-11-30").json()
    assert {"category": "Bills", "spending_minor": 14_000} in report["categories"]


def test_a_category_the_owner_already_chose_is_never_overwritten(client):
    household(client)
    client.put("/api/categories/rules", json={"payee": "Cafe Ltd", "category": "Groceries"})
    report = client.get("/api/reports/spending?months=3&end=2026-11-30").json()
    names = {c["category"] for c in report["categories"]}
    assert "Eating Out" in names and "Groceries" not in names


def test_the_rule_is_remembered_for_the_next_import(client):
    a, _ = household(client)
    client.put("/api/categories/rules", json={"payee": "Thames Water", "category": "Bills"})
    load(
        client,
        a,
        "11-11-11 11111111",
        [("05/12/2026", "-72.00", "", "Direct Debit to Thames Water")],
    )
    rows = client.get("/api/transactions?limit=50").json()["items"]
    december = next(t for t in rows if t["posted_on"] == "2026-12-05")
    assert december["category"] == "Bills"


def test_income_can_be_named_too_and_shows_in_the_report(client):
    household(client)
    client.put("/api/categories/rules", json={"payee": "A Tenant", "category": "Rental Income"})
    report = client.get("/api/reports/spending?months=3&end=2026-11-30").json()
    assert {"category": "Rental Income", "income_minor": 180_000} in report["income_categories"]


def test_a_blank_or_oversized_category_is_refused(client):
    household(client)
    for category in ("   ", "x" * 81):
        r = client.put(
            "/api/categories/rules", json={"payee": "Thames Water", "category": category}
        )
        assert r.status_code == 422


def test_several_rules_can_be_applied_at_once(client):
    household(client)
    r = client.put(
        "/api/categories/rules/bulk",
        json={
            "rules": [
                {"payee": "Thames Water", "category": "Bills"},
                {"payee": "A Tenant", "category": "Rental Income"},
            ]
        },
    )
    assert r.status_code == 200 and r.json()["updated"] == 3


def test_the_category_choices_include_the_usual_ones_and_any_already_used(client):
    household(client)
    names = suggestions(client)["categories"]
    assert {"Bills", "Housing", "Insurance", "Rental Income", "Eating Out"} <= set(names)


def test_the_payees_that_were_named_are_listed_with_their_category_and_how_much_it_covers(client):
    household(client)
    client.put("/api/categories/rules", json={"payee": "Thames Water", "category": "Bills"})
    client.put("/api/categories/rules", json={"payee": "A Tenant", "category": "Rental Income"})
    r = client.get("/api/categories/rules")
    assert r.status_code == 200, r.text
    rows = {p["payee"]: p for p in r.json()["rules"]}
    assert (rows["Thames Water"]["category"], rows["Thames Water"]["count"]) == ("Bills", 2)
    assert rows["Thames Water"]["total_minor"] == 14_000
    assert (rows["A Tenant"]["category"], rows["A Tenant"]["count"]) == ("Rental Income", 1)


def test_changing_a_rule_moves_the_payments_it_gave_but_not_the_ones_chosen_by_hand(client):
    a, _ = household(client)
    client.put("/api/categories/rules", json={"payee": "Thames Water", "category": "Bills"})
    rows = client.get("/api/transactions?limit=50").json()["items"]
    water = [t for t in rows if "Thames" in t["description"]]
    # the owner overrides one payment by hand
    client.put(f"/api/transactions/{water[0]['id']}", json={"category": "Housing"})
    r = client.put("/api/categories/rules", json={"payee": "Thames Water", "category": "Utilities"})
    assert r.json()["updated"] == 1
    after = {
        t["id"]: t["category"] for t in client.get("/api/transactions?limit=50").json()["items"]
    }
    assert sorted(after[t["id"]] for t in water) == ["Housing", "Utilities"]


def test_own_transfer_is_one_of_the_choices(client):
    household(client)
    assert "Own transfer" in suggestions(client)["categories"]


def test_a_payment_the_owner_set_by_hand_is_not_moved_even_if_it_matches_the_old_rule(client):
    household(client)
    client.put("/api/categories/rules", json={"payee": "Thames Water", "category": "Bills"})
    rows = client.get("/api/transactions?limit=50").json()["items"]
    water = [t for t in rows if "Thames" in t["description"]]
    # chosen by hand, and it happens to be the same word the rule gave
    assert (
        client.put(f"/api/transactions/{water[0]['id']}", json={"category": "Bills"}).status_code
        == 200
    )
    r = client.put("/api/categories/rules", json={"payee": "Thames Water", "category": "Utilities"})
    assert r.json()["updated"] == 1
    after = {
        t["id"]: t["category"] for t in client.get("/api/transactions?limit=50").json()["items"]
    }
    assert sorted(after[t["id"]] for t in water) == ["Bills", "Utilities"]


def test_payments_a_rule_gave_before_this_was_tracked_still_move_with_it(client, app):
    from njord.db import session_scope
    from njord.models import BankTransaction

    household(client)
    client.put("/api/categories/rules", json={"payee": "Thames Water", "category": "Bills"})
    with session_scope(app.state.engine) as s:  # as if given before the flag existed
        for tx in s.query(BankTransaction):
            tx.rule_applied = False
    from njord.categories.service import mark_rule_payments

    with session_scope(app.state.engine) as s:
        assert mark_rule_payments(s) == 2
    r = client.put("/api/categories/rules", json={"payee": "Thames Water", "category": "Utilities"})
    assert r.json()["updated"] == 2
