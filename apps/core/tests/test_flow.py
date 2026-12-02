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
    main = make_account(client, "Main", "current")
    other = make_account(client, "Other", "current")
    inst = client.post("/api/institutions", json={"name": "Brightwave"}).json()
    members = client.get("/api/members").json()
    isa = client.post(
        "/api/accounts",
        json={
            "institution_id": inst["id"],
            "name": "Cash ISA",
            "type": "cash_isa",
            "currency": "GBP",
            "owners": [{"member_id": members[0]["id"], "share_bp": 10000}],
        },
    )
    assert isa.status_code == 201, isa.text
    load(
        client,
        main,
        "11-11-11 11111111",
        [
            ("24/11/2026", "3000.00", "Salary", "Received From Employer Ltd"),
            ("06/11/2026", "1000.00", "Rental Income", "Received From Tenant Name"),
            ("07/11/2026", "-1500.00", "Housing", "Direct Debit to Lender"),
            ("08/11/2026", "-50.00", "Bills", "Direct Debit to Water Co"),
            ("10/11/2026", "-200.00", "Groceries", "Card Purchase Shop"),
            ("12/11/2026", "-100.00", "Eating Out", "Card Purchase Cafe"),
            ("15/11/2026", "-500.00", "", "Bill Payment to Brightwave Cash ISA"),
            ("27/11/2026", "-300.00", "", "Transfer to Sort Code 22-22-22"),
            ("28/11/2026", "-1.00", "General", "Card Purchase Late"),
        ],
    )
    load(client, other, "22-22-22 22222222", [("28/11/2026", "300.00", "", "Transfer from Main")])
    return main, other


def flow(client, period="latest"):
    r = client.get(f"/api/reports/flow?period={period}&end=2026-11-30")
    assert r.status_code == 200, r.text
    return r.json()


def by_label(data):
    return {n["label"]: n for n in data["nodes"]}


def test_money_in_is_followed_to_where_it_went_with_own_transfers_left_out(client):
    household(client)
    data = flow(client)
    assert data["total_in_minor"] == 400_000
    nodes = by_label(data)
    assert nodes["Salary"]["value_minor"] == 300_000 and nodes["Salary"]["column"] == 0
    assert nodes["Rental Income"]["value_minor"] == 100_000
    assert nodes["Bills and housing"]["value_minor"] == 155_000  # 1,500 + 50
    assert nodes["Everyday spending"]["value_minor"] == 30_100  # 200 + 100 + 1
    assert nodes["Saved and invested"]["value_minor"] == 50_000 + 164_900
    assert nodes["Housing"]["value_minor"] == 150_000 and nodes["Housing"]["column"] == 2
    assert nodes["Brightwave"]["value_minor"] == 50_000
    assert nodes["Left in accounts"]["value_minor"] == 164_900  # 4,000 - 1,550 - 301 - 500
    assert "Other sources" not in {n["label"] for n in data["nodes"] if n["column"] == 0}


def test_every_flow_balances_what_goes_into_a_node_comes_out_of_it_exactly(client):
    household(client)
    data = flow(client)
    inflow, outflow = {}, {}
    for link in data["links"]:
        outflow[link["source"]] = outflow.get(link["source"], 0) + link["value_minor"]
        inflow[link["target"]] = inflow.get(link["target"], 0) + link["value_minor"]
    for node in data["nodes"]:
        if node["column"] == 0:
            assert outflow[node["id"]] == node["value_minor"], node["label"]
        elif node["column"] == 1:
            assert inflow[node["id"]] == node["value_minor"], node["label"]
            assert outflow[node["id"]] == node["value_minor"], node["label"]
        else:
            assert inflow[node["id"]] == node["value_minor"], node["label"]
    assert (
        sum(n["value_minor"] for n in data["nodes"] if n["column"] == 0) == data["total_in_minor"]
    )


def test_spending_larger_than_income_is_funded_by_a_drawn_from_balances_source(client):
    main = make_account(client, "Main", "current")
    load(
        client,
        main,
        "11-11-11 11111111",
        [
            ("28/11/2026", "1000.00", "Salary", "Received From Employer Ltd"),
            ("07/11/2026", "-1500.00", "Housing", "Direct Debit to Lender"),
        ],
    )
    data = flow(client)
    nodes = by_label(data)
    assert nodes["Drawn from balances"]["value_minor"] == 50_000
    assert nodes["Drawn from balances"]["column"] == 0
    assert "Left in accounts" not in nodes
    assert data["total_in_minor"] == 150_000  # what went into the month, including the draw


def test_many_small_sources_and_categories_fold_into_other(client):
    main = make_account(client, "Main", "current")
    rows = [
        (f"{d:02d}/11/2026", "100.00", "", f"Received From Payer {chr(65 + d)}")
        for d in range(1, 8)
    ]
    rows += [(f"{d:02d}/11/2026", "-10.00", f"Cat {d}", "Card Purchase Shop") for d in range(1, 10)]
    rows.append(("28/11/2026", "-1.00", "Cat 1", "Card Purchase Shop"))
    load(client, main, "11-11-11 11111111", rows)
    data = flow(client)
    sources = [n for n in data["nodes"] if n["column"] == 0]
    assert len(sources) <= 5 and any(n["label"] == "Other sources" for n in sources)
    everyday = [n for n in data["nodes"] if n["column"] == 2 and n["group"] == "everyday"]
    assert len(everyday) <= 7 and any(n["label"] == "Other" for n in everyday)


def test_the_periods_are_the_latest_complete_month_the_one_before_and_the_year(client):
    main = make_account(client, "Main", "current")
    load(
        client,
        main,
        "11-11-11 11111111",
        [
            ("05/10/2026", "2000.00", "Salary", "Received From Employer Ltd"),
            ("06/10/2026", "-100.00", "Groceries", "Card Purchase Shop"),
            ("05/11/2026", "3000.00", "Salary", "Received From Employer Ltd"),
            ("29/11/2026", "-100.00", "Groceries", "Card Purchase Shop"),
        ],
    )
    assert flow(client, "latest")["total_in_minor"] == 300_000
    assert flow(client, "previous")["total_in_minor"] == 200_000
    year = flow(client, "year")
    assert year["total_in_minor"] == 500_000 and year["months"] == 12


def test_the_latest_period_skips_a_month_whose_statements_stop_early(client):
    main = make_account(client, "Main", "current")
    load(
        client,
        main,
        "11-11-11 11111111",
        [
            ("05/10/2026", "2000.00", "Salary", "Received From Employer Ltd"),
            ("28/10/2026", "-100.00", "Groceries", "Card Purchase Shop"),
            ("05/11/2026", "300.00", "Salary", "Received From Employer Ltd"),
            ("12/11/2026", "-10.00", "Groceries", "Card Purchase Shop"),  # statements stop here
        ],
    )
    data = flow(client, "latest")
    assert data["start"] == "2026-10-01" and data["total_in_minor"] == 200_000


def test_an_empty_database_gives_an_empty_flow(client):
    data = flow(client)
    assert data["nodes"] == [] and data["links"] == [] and data["total_in_minor"] == 0


def test_the_flow_needs_a_signed_in_user(anon):
    assert anon.get("/api/reports/flow").status_code in (401, 403)


def detail(client, node, period="latest"):
    from urllib.parse import quote

    r = client.get(f"/api/reports/flow/detail?node={quote(node)}&period={period}&end=2026-11-30")
    assert r.status_code == 200, (node, r.text)
    return r.json()


def test_a_category_node_shows_who_was_paid_and_the_payments_behind_it(client):
    household(client)
    d = detail(client, "dst:housing:Housing")
    assert d["node"]["label"] == "Housing" and d["total_minor"] == 150_000
    assert d["payees"] == [{"payee": "Lender", "total_minor": 150_000, "count": 1}]
    assert [(t["description"], t["amount_minor"]) for t in d["transactions"]] == [
        ("Direct Debit to Lender", -150_000)
    ]
    assert d["truncated"] is False


def test_a_group_node_breaks_down_into_its_categories_and_lists_all_its_payments(client):
    household(client)
    d = detail(client, "grp:housing")
    assert d["parts"] == [
        {"label": "Housing", "value_minor": 150_000},
        {"label": "Bills", "value_minor": 5_000},
    ]
    assert d["total_minor"] == 155_000 and len(d["transactions"]) == 2


def test_a_source_node_shows_the_payments_that_came_in(client):
    household(client)
    d = detail(client, "src:Salary")
    assert d["total_minor"] == 300_000
    assert [t["amount_minor"] for t in d["transactions"]] == [300_000]
    assert d["payees"][0]["payee"] == "Employer Ltd"


def test_money_paid_into_savings_shows_the_deposit(client):
    household(client)
    d = detail(client, "dst:saved:Brightwave")
    assert d["total_minor"] == 50_000
    assert [t["description"] for t in d["transactions"]] == ["Bill Payment to Brightwave Cash ISA"]


def test_what_is_left_has_no_payments_and_says_so(client):
    household(client)
    d = detail(client, "dst:saved:Left in accounts")
    assert d["transactions"] == [] and d["total_minor"] == 164_900
    assert "left" in d["note"].lower()


def test_a_draw_on_balances_has_no_payments_and_says_why(client):
    main = make_account(client, "Main", "current")
    load(
        client,
        main,
        "11-11-11 11111111",
        [
            ("28/11/2026", "1000.00", "Salary", "Received From Employer Ltd"),
            ("07/11/2026", "-1500.00", "Housing", "Direct Debit to Lender"),
        ],
    )
    d = detail(client, "src:Drawn from balances")
    assert d["transactions"] == [] and d["total_minor"] == 50_000
    assert "balances" in d["note"].lower()


def test_a_folded_other_node_lists_exactly_what_was_folded_into_it(client):
    main = make_account(client, "Main", "current")
    rows = [(f"{d:02d}/11/2026", "100.00", "Salary", "Received From Payer") for d in range(1, 3)]
    rows += [
        (f"{d:02d}/11/2026", f"-{d}0.00", f"Cat {d}", "Card Purchase Shop") for d in range(1, 9)
    ]
    rows.append(("28/11/2026", "-1.00", "Cat 1", "Card Purchase Shop"))
    load(client, main, "11-11-11 11111111", rows)
    other = next(n for n in flow(client)["nodes"] if n["label"] == "Other" and n["column"] == 2)
    d = detail(client, other["id"])
    assert d["total_minor"] == other["value_minor"]
    assert sum(-t["amount_minor"] for t in d["transactions"]) == other["value_minor"]
    assert all(t["category"] in {"Cat 1", "Cat 2", "Cat 3"} for t in d["transactions"])


def test_a_long_list_is_cut_at_fifty_newest_first_with_the_true_total(client):
    main = make_account(client, "Main", "current")
    rows = [("28/11/2026", "1000.00", "Salary", "Received From Employer Ltd")]
    rows += [
        (f"{1 + d % 27:02d}/11/2026", "-1.00", "Groceries", f"Card Purchase Shop {d}")
        for d in range(60)
    ]
    load(client, main, "11-11-11 11111111", rows)
    d = detail(client, "dst:everyday:Groceries")
    assert len(d["transactions"]) == 50 and d["truncated"] is True and d["count"] == 60
    assert d["total_minor"] == 6_000
    dates = [t["posted_on"] for t in d["transactions"]]
    assert dates == sorted(dates, reverse=True)


def test_an_unknown_node_is_a_404_and_the_detail_needs_a_session(client, anon):
    household(client)
    assert (
        client.get("/api/reports/flow/detail?node=dst:housing:Nope&end=2026-11-30").status_code
        == 404
    )
    assert client.get("/api/reports/flow/detail?node=nonsense&end=2026-11-30").status_code == 404
    assert anon.get("/api/reports/flow/detail?node=grp:housing").status_code in (401, 403)


def focus(client, node, period="latest"):
    from urllib.parse import quote

    r = client.get(f"/api/reports/flow/focus?node={quote(node)}&period={period}&end=2026-11-30")
    assert r.status_code == 200, (node, r.text)
    return r.json()


def balanced(data):
    """Every middle node passes on exactly what it takes in; the first column and the leaves match
    their value. (A category's focus starts at its group, column 1.)"""
    inflow, outflow = {}, {}
    for link in data["links"]:
        outflow[link["source"]] = outflow.get(link["source"], 0) + link["value_minor"]
        inflow[link["target"]] = inflow.get(link["target"], 0) + link["value_minor"]
    first = min(n["column"] for n in data["nodes"])
    last = max(n["column"] for n in data["nodes"])
    for n in data["nodes"]:
        if n["column"] == first:
            assert outflow.get(n["id"], 0) == n["value_minor"], n["label"]
        else:
            assert inflow.get(n["id"], 0) == n["value_minor"], n["label"]
            if n["column"] < last:
                assert outflow.get(n["id"], 0) == n["value_minor"], n["label"]


def test_focusing_a_group_redraws_the_sources_that_fed_it_and_its_categories(client):
    household(client)
    d = focus(client, "grp:housing")
    labels = {n["label"]: n for n in d["nodes"]}
    assert {n["label"] for n in d["nodes"] if n["column"] == 0} == {"Salary", "Rental Income"}
    assert labels["Bills and housing"]["column"] == 1
    assert (labels["Housing"]["column"], labels["Bills"]["column"]) == (2, 2)
    assert max(n["column"] for n in d["nodes"]) == 2  # no payee column at this level
    assert labels["Bills and housing"]["value_minor"] == 155_000
    assert sum(n["value_minor"] for n in d["nodes"] if n["column"] == 0) == 155_000
    balanced(d)
    assert d["breadcrumb"] == [
        {"id": "grp:housing", "label": "Bills and housing", "value_minor": 155_000}
    ]
    assert d["total_in_minor"] == 155_000 and d["all_minor"] == 400_000


def test_focusing_a_category_draws_its_group_slice_the_category_and_its_payees(client):
    household(client)
    d = focus(client, "dst:housing:Bills")
    labels = {n["label"]: n for n in d["nodes"]}
    assert labels["Bills and housing"]["value_minor"] == 5_000  # only Bills' slice of the group
    assert labels["Bills"]["value_minor"] == 5_000 and labels["Water Co"]["value_minor"] == 5_000
    assert [n["column"] for n in d["nodes"]] == [1, 2, 3]  # group, category, payees: no sources
    assert labels["Water Co"]["id"] == "pay:housing:Bills:Water Co"
    assert "Housing" not in labels and "Salary" not in labels
    balanced(d)
    assert d["breadcrumb"] == [
        {"id": "grp:housing", "label": "Bills and housing", "value_minor": 155_000},
        {"id": "dst:housing:Bills", "label": "Bills", "value_minor": 5_000},
    ]
    assert d["total_in_minor"] == 5_000 and d["all_minor"] == 400_000


def test_focusing_a_source_follows_its_money_through_the_groups_to_categories(client):
    household(client)
    d = focus(client, "src:Salary")
    assert max(n["column"] for n in d["nodes"]) == 2  # source, groups, categories
    assert sum(n["value_minor"] for n in d["nodes"] if n["column"] == 0) == 300_000
    assert sum(n["value_minor"] for n in d["nodes"] if n["column"] == 2) == 300_000
    balanced(d)


def test_what_is_left_has_no_payees_to_follow(client):
    household(client)
    d = focus(client, "dst:saved:Left in accounts")
    assert max(n["column"] for n in d["nodes"]) == 2
    balanced(d)


def test_the_biggest_eight_payees_stay_and_the_rest_fold_into_other_payees(client):
    main = make_account(client, "Main", "current")
    rows = [("28/11/2026", "5000.00", "Salary", "Received From Employer Ltd")]
    rows += [
        (
            f"{d + 1:02d}/11/2026",
            f"-{(d + 1) * 10}.00",
            "Groceries",
            f"Card Purchase Shop {chr(65 + d)}",
        )
        for d in range(11)
    ]
    load(client, main, "11-11-11 11111111", rows)
    d = focus(client, "dst:everyday:Groceries")
    payees = [n for n in d["nodes"] if n["column"] == 3]
    assert [n["label"] for n in payees[:8]] == [f"Shop {c}" for c in "KJIHGFED"]
    other = payees[8]
    assert len(payees) == 9 and other["id"] == "pay:everyday:Groceries:Other payees"
    assert other["label"] == "Other payees (3)" and other["folded"] == 3
    assert other["value_minor"] == 1_000 + 2_000 + 3_000  # shops A, B and C
    assert all("folded" not in n for n in payees[:8])
    balanced(d)


def test_eight_payees_or_fewer_are_all_shown(client):
    main = make_account(client, "Main", "current")
    rows = [("28/11/2026", "5000.00", "Salary", "Received From Employer Ltd")]
    rows += [
        (f"{d + 1:02d}/11/2026", "-10.00", "Groceries", f"Card Purchase Shop {chr(65 + d)}")
        for d in range(8)
    ]
    load(client, main, "11-11-11 11111111", rows)
    payees = [n for n in focus(client, "dst:everyday:Groceries")["nodes"] if n["column"] == 3]
    assert len(payees) == 8 and not any("Other payees" in n["label"] for n in payees)


def test_focus_on_an_unknown_node_is_a_404_and_needs_a_session(client, anon):
    household(client)
    assert (
        client.get("/api/reports/flow/focus?node=dst:housing:Nope&end=2026-11-30").status_code
        == 404
    )
    assert anon.get("/api/reports/flow/focus?node=grp:housing").status_code in (401, 403)
