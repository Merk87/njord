"""Money flow for the redesign: whose money (view=), one payee's payments, and the usual month.

Synthetic data only. Members are Alex (id 1) and Sam (id 2), created by the app fixture.
"""

from urllib.parse import quote

from api_helpers import make_account
from tx_helpers import ALEX, SAM, household, load


def get(client, path, **params):
    query = "&".join(f"{k}={quote(str(v))}" for k, v in params.items())
    r = client.get(f"/api/{path}?{query}")
    assert r.status_code == 200, (path, params, r.text)
    return r.json()


def flow(client, view="household", **params):
    return get(client, "reports/flow", end="2026-11-30", view=view, **params)


def values(data):
    return {n["id"]: n["value_minor"] for n in data["nodes"]}


# --- view= ------------------------------------------------------------------------------------


def test_a_member_sees_their_share_of_each_payment_and_the_members_add_up_to_the_household(
    client,
):
    household(client)
    whole, alex, sam = flow(client), flow(client, f"member:{ALEX}"), flow(client, f"member:{SAM}")
    assert whole["view"] == "household" and alex["view"] == f"member:{ALEX}"
    h, a, s = values(whole), values(alex), values(sam)
    # 1,000.01 at 60/40 with the largest remainder: Alex takes the odd penny.
    assert (a["dst:housing:Housing"], s["dst:housing:Housing"]) == (60_001, 40_000)
    assert a["src:Salary"] == 300_000 and s["src:Salary"] == 200_000
    for node in ("src:Salary", "dst:housing:Housing", "dst:everyday:Groceries"):
        assert a.get(node, 0) + s.get(node, 0) == h[node], node
    assert s["dst:everyday:Eating Out"] == h["dst:everyday:Eating Out"] == 2_000
    assert "dst:everyday:Eating Out" not in a  # Sam's own account: not in Alex's view


def test_the_joint_view_has_only_the_shared_accounts_at_full_value(client):
    household(client)
    joint = values(flow(client, "joint"))
    assert joint["dst:housing:Housing"] == 100_001
    assert joint["dst:everyday:Groceries"] == 3_433  # 33.33 + 1.00, only the joint account's
    assert "src:Salary" not in joint and "dst:everyday:Eating Out" not in joint


def test_a_transfer_between_own_accounts_stays_out_of_every_view(client):
    household(client)
    for view in ("household", "joint", f"member:{ALEX}", f"member:{SAM}"):
        data = flow(client, view)
        labels = {n["label"] for n in data["nodes"]}
        # Only the joint side of the transfer is in the joint and Sam's views; it is still a
        # transfer, never income.
        assert not any("Transfer" in label or "Joint Bills" in label for label in labels), view
        assert {n["label"] for n in data["nodes"] if n["column"] == 0} <= {
            "Salary",
            "Drawn from balances",
        }, view


def test_an_unknown_view_is_a_404_like_the_overview(client):
    household(client)
    for view in ("member:99", "everyone", "member:x"):
        for path in ("reports/flow", "reports/flow/focus", "reports/flow/detail"):
            r = client.get(f"/api/{path}?node=grp:housing&end=2026-11-30&view={view}")
            assert r.status_code == 404, (path, view)
        assert client.get(f"/api/reports/overview?view={view}").status_code == 404


def test_focus_and_detail_take_the_view_too(client):
    household(client)
    f = get(client, "reports/flow/focus", node="grp:housing", end="2026-11-30", view="member:2")
    assert next(n for n in f["nodes"] if n["id"] == "grp:housing")["value_minor"] == 40_000
    assert f["view"] == "member:2"
    d = get(
        client, "reports/flow/detail", node="dst:housing:Housing", end="2026-11-30", view="member:2"
    )
    assert d["total_minor"] == 40_000 and d["count"] == 1
    tx = d["transactions"][0]
    assert tx["amount_minor"] == -100_001 and tx["share_minor"] == -40_000
    assert tx["payee"] == "Lender" and tx["account_name"] == "Joint Bills"


# --- payee= on the detail ---------------------------------------------------------------------


def shops(client, count=11):
    main = make_account(client, "Main", "current")
    rows = [("28/11/2026", "5000.00", "Salary", "Received From Employer Ltd")]
    for d in range(count):
        amount = f"-{(d + 1) * 10}.00"
        rows.append(
            (f"{d + 1:02d}/11/2026", amount, "Groceries", f"Card Purchase Shop {chr(65 + d)}")
        )
        rows.append(
            (f"{d + 2:02d}/11/2026", amount, "Groceries", f"Card Purchase Shop {chr(65 + d)}")
        )
    load(client, main, "11-11-11 11111111", rows)


def detail(client, node="dst:everyday:Groceries", **params):
    return get(client, "reports/flow/detail", node=node, end="2026-11-30", **params)


def test_the_detail_of_a_category_can_be_narrowed_to_one_payee(client):
    shops(client)
    d = detail(client, payee="Shop E")
    assert d["payee"] == "Shop E" and d["count"] == 2 and d["total_minor"] == 10_000
    assert {t["payee"] for t in d["transactions"]} == {"Shop E"}
    assert d["truncated"] is False and d["payees"] == [
        {"payee": "Shop E", "total_minor": 10_000, "count": 2}
    ]


def test_other_payees_lists_exactly_the_payees_the_focus_folds(client):
    shops(client)
    focus = get(client, "reports/flow/focus", node="dst:everyday:Groceries", end="2026-11-30")
    other = next(n for n in focus["nodes"] if n["id"].endswith(":Other payees"))
    d = detail(client, payee="Other payees")
    assert {t["payee"] for t in d["transactions"]} == {"Shop A", "Shop B", "Shop C"}
    assert d["count"] == 6 and d["total_minor"] == other["value_minor"] == 12_000


def test_an_unknown_payee_gives_an_empty_list_not_an_error(client):
    shops(client)
    d = detail(client, payee="Nobody at all")
    assert d["transactions"] == [] and d["count"] == 0 and d["total_minor"] == 0
    assert d["payees"] == [] and d["truncated"] is False


def test_a_payee_filter_keeps_the_cut_at_fifty_honest(client):
    main = make_account(client, "Main", "current")
    rows = [("28/11/2026", "1000.00", "Salary", "Received From Employer Ltd")]
    rows += [
        (f"{1 + d % 27:02d}/11/2026", "-1.00", "Groceries", "Card Purchase Big") for d in range(55)
    ]
    rows += [("05/11/2026", "-2.00", "Groceries", "Card Purchase Small")]
    load(client, main, "11-11-11 11111111", rows)
    d = detail(client, payee="Big")
    assert d["count"] == 55 and len(d["transactions"]) == 50 and d["truncated"] is True
    assert d["total_minor"] == 5_500
    small = detail(client, payee="Small")
    assert small["count"] == 1 and small["truncated"] is False


# --- usual_minor ------------------------------------------------------------------------------

# Groceries in the six months before November; September has money but no groceries (a 0).
HISTORY = {
    5: "-100.00",
    6: "-200.01",
    7: "-300.00",
    8: "-400.00",
    9: None,
    10: "-600.00",
}


def months_of_data(client, history=HISTORY, november="-250.00"):
    main = make_account(client, "Main", "current")
    rows = []
    for month, groceries in {**history, 11: november}.items():
        rows.append((f"28/{month:02d}/2026", "1000.00", "Salary", "Received From Employer Ltd"))
        if groceries:
            rows.append((f"10/{month:02d}/2026", groceries, "Groceries", "Card Purchase Shop"))
    load(client, main, "11-11-11 11111111", rows)


def by_id(data):
    return {n["id"]: n for n in data["nodes"]}


def test_usual_is_the_median_of_the_six_months_before_with_a_half_even_middle(client):
    months_of_data(client)
    nodes = by_id(flow(client))
    # 0, 100.00, 200.01, 300.00, 400.00, 600.00: the middle two average 250.005 -> 250.00 (even).
    assert nodes["dst:everyday:Groceries"]["value_minor"] == 25_000
    assert nodes["dst:everyday:Groceries"]["usual_minor"] == 25_000
    assert nodes["src:Salary"]["usual_minor"] == 100_000
    assert nodes["grp:everyday"]["usual_minor"] == 25_000
    assert all("usual_minor" in n for n in nodes.values())
    # The difference comes ready-made, so the dashboard never subtracts money itself.
    assert all(
        n["vs_usual_minor"]
        == (None if n["usual_minor"] is None else n["value_minor"] - n["usual_minor"])
        for n in nodes.values()
    )


def test_a_month_with_no_money_at_all_does_not_count(client):
    history = {**HISTORY}
    months_of_data(client, history={m: v for m, v in history.items() if m != 9})
    # Five months left: 100.00, 200.01, 300.00, 400.00, 600.00 -> 300.00.
    assert by_id(flow(client))["dst:everyday:Groceries"]["usual_minor"] == 30_000


def test_fewer_than_three_months_with_money_give_no_usual(client):
    months_of_data(client, history={9: "-100.00", 10: "-200.00"})
    nodes = by_id(flow(client))
    assert nodes["dst:everyday:Groceries"]["usual_minor"] is None
    assert nodes["src:Salary"]["usual_minor"] is None
    assert nodes["dst:everyday:Groceries"]["vs_usual_minor"] is None


def test_a_year_has_no_usual(client):
    months_of_data(client)
    nodes = flow(client, period="year")["nodes"]
    assert nodes and all(n["usual_minor"] is None for n in nodes)


def test_the_previous_month_compares_with_the_six_before_it(client):
    months_of_data(client)
    data = flow(client, period="previous")  # October; May to September have money
    assert data["start"] == "2026-10-01"
    # 0, 100.00, 200.01, 300.00, 400.00 -> 200.01
    assert by_id(data)["dst:everyday:Groceries"]["usual_minor"] == 20_001


def test_focus_nodes_carry_the_usual_of_the_same_focus(client):
    months_of_data(client)
    f = get(client, "reports/flow/focus", node="dst:everyday:Groceries", end="2026-11-30")
    nodes = by_id(f)
    assert nodes["pay:everyday:Groceries:Shop"]["usual_minor"] == 25_000
    assert nodes["grp:everyday"]["usual_minor"] == 25_000  # the group's slice for Groceries
    assert f["node"]["usual_minor"] == 25_000
    g = by_id(get(client, "reports/flow/focus", node="grp:everyday", end="2026-11-30"))
    assert g["src:Salary"]["usual_minor"] == 25_000  # Salary's share of everyday spending
    assert g["dst:everyday:Groceries"]["usual_minor"] == 25_000


def test_usual_follows_the_view(client):
    household(client)
    # Only November has data here, so there is no usual in any view; the key is always there.
    for view in ("household", "joint", f"member:{ALEX}"):
        assert all(n["usual_minor"] is None for n in flow(client, view)["nodes"])
