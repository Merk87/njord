from api_helpers import make_account

TODAY = "2026-11-30"


def csv_rows(account, rows):
    head = "Number,Date,Account,Amount,Subcategory,Memo\r\n"
    return head + "".join(
        f"{i},{d},{account},{amt},,{memo}\r\n" for i, (d, amt, memo) in enumerate(rows)
    )


def monthly(day, amount, memo, months=(6, 7, 8, 9, 10, 11)):
    return [(f"{day:02d}/{m:02d}/2026", amount, memo) for m in months]


def load(client, acct, ref, rows):
    r = client.post(
        f"/api/imports/transactions/commit?account_id={acct['id']}",
        files={"file": ("x.csv", csv_rows(ref, rows).encode(), "text/csv")},
    )
    assert r.status_code == 200, r.text


def snapshot(client, acct, amount, on=TODAY):
    r = client.post(
        "/api/snapshots", json={"account_id": acct["id"], "as_of": on, "amount": amount}
    )
    assert r.status_code == 201, r.text


def household(client):
    pay = make_account(client, "Pay", "current")
    joint = make_account(client, "Joint", "current")
    partner = make_account(client, "Partner", "current")
    load(
        client,
        pay,
        "11-11-11 11111111",
        monthly(24, "3000.00", "RECEIVED FROM EMPLOYER LTD")
        + monthly(5, "-400.00", "DIRECT DEBIT TO OWN BILL"),
    )
    load(
        client,
        joint,
        "22-22-22 22222222",
        monthly(6, "1800.00", "RECEIVED FROM RENT PAYER")
        + monthly(7, "-2500.00", "DIRECT DEBIT TO MORTGAGE LENDER")
        + monthly(15, "-300.00", "DIRECT DEBIT TO COUNCIL TAX"),
    )
    load(client, partner, "33-33-33 33333333", monthly(10, "-150.00", "DIRECT DEBIT TO PHONE CO"))
    snapshot(client, pay, "1000.00")
    snapshot(client, joint, "500.00")
    snapshot(client, partner, "100.00")
    for acct, buffer in ((pay, "200.00"), (joint, "100.00"), (partner, "50.00")):
        assert (
            client.put(f"/api/planner/buffers/{acct['id']}", json={"buffer": buffer}).status_code
            == 200
        )
    return pay, joint, partner


def plan(client, days=31):
    r = client.get(f"/api/planner?as_of={TODAY}&days={days}")
    assert r.status_code == 200, r.text
    return r.json()


def test_the_plan_finds_the_recurring_items_and_says_what_to_move(client):
    pay, joint, partner = household(client)
    p = plan(client)
    moves = {(t["to_account_id"], t["by"]): t for t in p["transfers"]}
    assert moves[(joint["id"], "2026-12-06")]["amount_minor"] == 60_000
    assert moves[(partner["id"], "2026-12-09")]["amount_minor"] == 10_000
    assert all(t["from_account_id"] == pay["id"] for t in p["transfers"])
    # Pay goes 1,000 - 400 - 600 - 100 = -100 before the salary, 300 under its 200 buffer
    assert p["source_account_id"] == pay["id"] and p["shortfall_minor"] == 30_000
    # income: salary 3,000 + rent 1,800; outgoings: 400 + 2,500 + 300 + 150
    assert p["income_minor"] == 480_000 and p["outgoings_minor"] == 335_000


def test_the_items_are_listed_with_their_day_and_amount(client):
    pay, joint, _ = household(client)
    items = plan(client)["items"]
    mortgage = next(i for i in items if "MORTGAGE" in i["label"].upper())
    assert (
        mortgage["account_id"],
        mortgage["direction"],
        mortgage["amount_minor"],
        mortgage["day"],
    ) == (joint["id"], "out", 250_000, 7)
    assert mortgage["source"] == "history" and mortgage["ignored"] is False


def test_an_ignored_item_leaves_the_plan_and_can_be_brought_back(client):
    pay, joint, _ = household(client)
    mortgage = next(i for i in plan(client)["items"] if "MORTGAGE" in i["label"].upper())
    body = {"account_id": joint["id"], "key": mortgage["key"], "ignored": True}
    assert client.put("/api/planner/items", json=body).status_code == 200
    p = plan(client)
    assert next(i for i in p["items"] if i["key"] == mortgage["key"])["ignored"] is True
    assert p["outgoings_minor"] == 335_000 - 250_000
    client.put("/api/planner/items", json={**body, "ignored": False})
    assert plan(client)["outgoings_minor"] == 335_000


def test_an_amount_can_be_overridden(client):
    pay, joint, _ = household(client)
    mortgage = next(i for i in plan(client)["items"] if "MORTGAGE" in i["label"].upper())
    client.put(
        "/api/planner/items",
        json={"account_id": joint["id"], "key": mortgage["key"], "amount": "2,600.00"},
    )
    shown = next(i for i in plan(client)["items"] if i["key"] == mortgage["key"])
    assert shown["amount_minor"] == 260_000 and shown["overridden"] is True


def test_a_buffer_is_validated_and_shown(client):
    pay, joint, _ = household(client)
    assert (
        client.put(f"/api/planner/buffers/{joint['id']}", json={"buffer": "abc"}).status_code == 422
    )
    row = next(a for a in plan(client)["accounts"] if a["account_id"] == joint["id"])
    assert row["buffer_minor"] == 10_000 and row["opening_minor"] == 50_000


def test_a_typed_amount_that_could_be_misread_is_refused_with_the_reason(client):
    _, joint, _ = household(client)
    r = client.put(f"/api/planner/buffers/{joint['id']}", json={"buffer": "1,500"})
    assert r.status_code == 422 and "could be read two ways" in r.json()["detail"]
    r = client.put(f"/api/planner/buffers/{joint['id']}", json={"buffer": "1.234,56"})
    assert r.status_code == 422 and "Group thousands with a space" in r.json()["detail"]
    assert (
        client.put(f"/api/planner/buffers/{joint['id']}", json={"buffer": "1 500"}).status_code
        == 200
    )
    row = next(a for a in plan(client)["accounts"] if a["account_id"] == joint["id"])
    assert row["buffer_minor"] == 150_000


def test_a_balance_that_is_a_while_old_is_called_out(client):
    household(client)
    old = make_account(client, "Old", "current")
    snapshot(client, old, "10.00", "2026-11-10")
    p = plan(client)
    row = next(a for a in p["accounts"] if a["account_id"] == old["id"])
    assert row["opening_as_of"] == "2026-11-10"
    assert any("Old" in n and "2026-11-10" in n for n in p["notes"])


def test_a_card_paid_from_a_current_account_is_an_expected_payment(client):
    pay, joint, _ = household(client)
    card = make_account(client, "Card", "credit_card")
    bills = ["2,000.00", "2,400.00", "3,000.00", "2,800.00"]
    for month, amount in zip((8, 9, 10, 11), bills, strict=True):
        snapshot(client, card, amount, f"2026-{month:02d}-12")
    load(
        client,
        pay,
        "11-11-11 11111111",
        [
            (f"25/{m:02d}/2026", f"-{a.replace(',', '')}", "BILL PAYMENT TO CARD ISSUER")
            for m, a in zip((8, 9, 10, 11), bills, strict=True)
        ],
    )
    items = plan(client)["items"]
    paying = next(i for i in items if i["source"] == "card")
    assert (paying["account_id"], paying["day"], paying["amount_minor"]) == (
        pay["id"],
        25,
        280_000,
    )  # median of the last three


def test_the_default_buffer_is_zero_for_an_account_that_never_pays_anything(client):
    pay = make_account(client, "Pay", "current")
    staging = make_account(client, "Staging", "current")
    load(client, pay, "11-11-11 11111111", monthly(5, "-400.00", "DIRECT DEBIT TO OWN BILL"))
    snapshot(client, pay, "1000.00")
    snapshot(client, staging, "10.00")
    rows = {a["account_id"]: a for a in plan(client)["accounts"]}
    assert rows[pay["id"]]["buffer_minor"] == 20_000  # the default for an account that pays things
    assert rows[staging["id"]]["buffer_minor"] == 0 and rows[staging["id"]]["need_minor"] == 0


def test_a_dollar_account_counts_in_pounds_at_the_stored_rate(client):
    household(client)
    usd = make_account(client, "Dollar staging", "current", currency="USD")
    snapshot(client, usd, "12000.00")
    r = client.post(
        "/api/fx-rates", json={"as_of": "2026-11-27", "base": "USD", "quote": "GBP", "rate": "0.76"}
    )
    assert r.status_code == 201, r.text
    p = plan(client)
    row = next(a for a in p["accounts"] if a["account_id"] == usd["id"])
    assert row["opening_minor"] == 912_000  # 12,000.00 USD x 0.76, half-even
    assert (row["currency"], row["native_opening_minor"]) == ("USD", 1_200_000)
    assert row["fx_rate"] == "0.76000000" and row["fx_as_of"] == "2026-11-27"
    assert usd["id"] not in {t["from_account_id"] for t in p["transfers"]}
    assert p["notes"] == [] or all("Dollar staging" not in n for n in p["notes"])


def test_a_foreign_account_without_a_rate_is_left_out_and_says_so(client):
    household(client)
    usd = make_account(client, "Dollar staging", "current", currency="USD")
    snapshot(client, usd, "12000.00")
    p = plan(client)
    assert usd["id"] not in {a["account_id"] for a in p["accounts"]}
    assert any("Dollar staging" in n and "rate" in n for n in p["notes"])


def test_a_pound_account_reports_no_conversion(client):
    household(client)
    row = plan(client)["accounts"][0]
    assert (row["currency"], row["native_opening_minor"], row["fx_rate"]) == ("GBP", None, None)


def test_an_item_can_be_given_a_name_that_shows_everywhere_and_can_be_cleared(client):
    pay, joint, _ = household(client)
    mortgage = next(i for i in plan(client)["items"] if "MORTGAGE" in i["label"].upper())
    original = mortgage["label"]
    body = {"account_id": joint["id"], "key": mortgage["key"]}
    assert (
        client.put("/api/planner/items", json={**body, "label": "  Solar panels "}).status_code
        == 200
    )
    p = plan(client)
    shown = next(i for i in p["items"] if i["key"] == mortgage["key"])
    assert (shown["label"], shown["detected_label"]) == ("Solar panels", original)
    events = next(a for a in p["accounts"] if a["account_id"] == joint["id"])["events"]
    assert "Solar panels" in {e["label"] for e in events}
    client.put("/api/planner/items", json={**body, "label": "   "})
    shown = next(i for i in plan(client)["items"] if i["key"] == mortgage["key"])
    assert shown["label"] == original


def test_a_name_does_not_disturb_an_amount_or_ignore_already_set(client):
    pay, joint, _ = household(client)
    mortgage = next(i for i in plan(client)["items"] if "MORTGAGE" in i["label"].upper())
    body = {"account_id": joint["id"], "key": mortgage["key"]}
    client.put("/api/planner/items", json={**body, "amount": "2,600.00", "ignored": True})
    client.put("/api/planner/items", json={**body, "label": "Mortgage"})
    shown = next(i for i in plan(client)["items"] if i["key"] == mortgage["key"])
    assert (shown["amount_minor"], shown["ignored"], shown["label"]) == (260_000, True, "Mortgage")


def test_a_name_that_is_too_long_is_refused(client):
    pay, joint, _ = household(client)
    key = plan(client)["items"][0]["key"]
    body = {"account_id": joint["id"], "key": key, "label": "x" * 81}
    assert client.put("/api/planner/items", json=body).status_code == 422


def test_a_regular_payment_marked_as_an_own_transfer_is_not_planned_as_income(client):
    pay, joint, partner = household(client)
    load(
        client,
        partner,
        "33-33-33 33333333",
        monthly(12, "400.00", "RECEIVED FROM PAYPAL"),
    )
    assert any("PAYPAL" in i["label"].upper() for i in plan(client)["items"])
    client.put("/api/categories/rules", json={"payee": "Paypal", "category": "Own transfer"})
    assert not any("PAYPAL" in i["label"].upper() for i in plan(client)["items"])


def test_a_card_paid_off_in_full_does_not_zero_out_the_expected_bill(client):
    pay, joint, _ = household(client)
    card = make_account(client, "Card", "credit_card")
    bills = ["2,000.00", "2,400.00", "3,000.00", "0.00", "0.00"]
    for month, amount in zip((7, 8, 9, 10, 11), bills, strict=True):
        snapshot(client, card, amount, f"2026-{month:02d}-12")
    load(
        client,
        pay,
        "11-11-11 11111111",
        [
            (f"25/{m:02d}/2026", f"-{a.replace(',', '')}", "BILL PAYMENT TO CARD ISSUER")
            for m, a in zip((7, 8, 9), bills[:3], strict=True)
        ],
    )
    paying = next(i for i in plan(client)["items"] if i["source"] == "card")
    assert paying["amount_minor"] == 240_000  # the median of the last three bills that were due


def test_leaving_a_payment_out_of_the_reports_does_not_hide_it_from_the_cash_plan(client):
    pay, joint, partner = household(client)
    rows = client.get(f"/api/transactions?account_id={partner['id']}&limit=50").json()["items"]
    assert rows
    for row in rows:  # untick "Counts" on every phone payment: the money still left the account
        assert (
            client.put(f"/api/transactions/{row['id']}", json={"excluded": True}).status_code == 200
        )
    items = plan(client)["items"]
    assert any(i["account_id"] == partner["id"] and "PHONE" in i["label"].upper() for i in items)


def _flow(client, account, name, amount, day, start, direction="out"):
    r = client.post(
        "/api/flows",
        json={
            "name": name,
            "direction": direction,
            "amount": amount,
            "currency": "GBP",
            "frequency": "monthly",
            "day": day,
            "start_date": start,
            "account_id": account["id"],
        },
    )
    assert r.status_code in (200, 201), r.text


def _events(client, account, days=31):
    p = plan(client, days)
    return [
        (e["on"], e["label"])
        for a in p["accounts"]
        if a["account_id"] == account["id"]
        for e in a["events"]
        if e["kind"] == "item"
    ]


def test_a_standing_order_that_starts_within_the_horizon_is_in_the_plan_from_its_start(client):
    pay, _, _ = household(client)
    _flow(client, pay, "New gym", "100.00", 15, "2026-12-10")  # starts in ten days
    assert ("2026-12-15", "New gym") in _events(client, pay)


def test_a_flow_that_starts_after_the_horizon_is_not_in_it_yet(client):
    pay, _, _ = household(client)
    _flow(client, pay, "Far away", "100.00", 15, "2027-03-01")
    assert not any(label == "Far away" for _, label in _events(client, pay, days=60))


def test_a_flow_that_has_ended_is_left_out(client):
    pay, _, _ = household(client)
    r = client.post(
        "/api/flows",
        json={
            "name": "Old",
            "direction": "out",
            "amount": "50.00",
            "currency": "GBP",
            "frequency": "monthly",
            "day": 12,
            "start_date": "2026-01-01",
            "end_date": "2026-11-01",
            "account_id": pay["id"],
        },
    )
    assert r.status_code in (200, 201)
    assert not any(label == "Old" for _, label in _events(client, pay))


def test_a_new_flow_replaces_the_detected_payment_only_from_its_start(client):
    pay, _, _ = household(client)  # a detected 400.00 on the 5th every month
    _flow(client, pay, "Own bill, new deal", "410.00", 5, "2026-12-10")
    events = _events(client, pay, days=60)
    assert ("2026-12-05", "DIRECT DEBIT TO OWN BILL") in events  # before the new deal starts
    assert ("2027-01-05", "Own bill, new deal") in events  # after it
    assert ("2027-01-05", "DIRECT DEBIT TO OWN BILL") not in events  # not counted twice


def test_each_account_has_its_balance_for_every_day_with_and_without_the_transfers(client):
    household(client)
    data = plan(client, days=31)
    joint = next(a for a in data["accounts"] if a["name"] == "Joint")
    assert [d["on"] for d in joint["daily"]] == [d["on"] for d in joint["daily_before"]]
    assert joint["daily"][0]["on"] == data["start"] and joint["daily"][-1]["on"] == data["end"]
    assert len(joint["daily"]) == 31
    assert all(isinstance(d["balance_minor"], int) for d in joint["daily"])
    assert min(d["balance_minor"] for d in joint["daily_before"]) == joint["lowest_before_minor"]
    assert min(d["balance_minor"] for d in joint["daily"]) == joint["lowest_minor"]
    assert joint["daily"][-1]["balance_minor"] == joint["closing_minor"]
    moved = {t["by"]: t["amount_minor"] for t in data["transfers"] if t["to_name"] == "Joint"}
    for before, after in zip(joint["daily_before"], joint["daily"], strict=True):
        if before["on"] >= min(moved):
            assert after["balance_minor"] - before["balance_minor"] == sum(moved.values())


def test_the_plan_is_in_the_general_currency_and_converts_the_rest(client):
    pay, joint, partner = household(client)
    assert plan(client)["currency"] == "GBP"
    euro = make_account(client, "Euro current", "current", currency="EUR")
    snapshot(client, euro, "900.00")
    client.post(
        "/api/fx-rates", json={"as_of": TODAY, "base": "GBP", "quote": "EUR", "rate": "1.15"}
    )
    client.put("/api/settings/currency", json={"currency": "EUR"})
    p = plan(client)
    assert p["currency"] == "EUR"
    rows = {a["account_id"]: a for a in p["accounts"]}
    assert rows[euro["id"]]["opening_minor"] == 90_000  # already in euros
    assert rows[pay["id"]]["opening_minor"] == 115_000  # £1,000 at 1.15
    assert rows[pay["id"]]["native_opening_minor"] == 100_000
    # A buffer is typed in the plan's currency.
    r = client.put(f"/api/planner/buffers/{euro['id']}", json={"buffer": "250.00"})
    assert r.status_code == 200
    assert {a["account_id"]: a for a in plan(client)["accounts"]}[euro["id"]][
        "buffer_minor"
    ] == 25_000


def test_a_scheduled_payment_in_another_currency_is_named_in_the_notes(client):
    household(client)
    euro = make_account(client, "Euro current", "current", currency="EUR")
    snapshot(client, euro, "900.00")
    client.post(
        "/api/fx-rates", json={"as_of": TODAY, "base": "EUR", "quote": "GBP", "rate": "0.85"}
    )
    r = client.post(
        "/api/flows",
        json={
            "name": "Phone in Spain",
            "direction": "out",
            "amount": "20.00",
            "currency": "EUR",
            "frequency": "monthly",
            "day": 5,
            "start_date": "2026-01-05",
            "account_id": euro["id"],
        },
    )
    assert r.status_code == 201, r.text
    notes = plan(client)["notes"]
    assert any("Phone in Spain" in n and "EUR" in n for n in notes)
