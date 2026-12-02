"""Spending for the redesign: whose money (view=) and each category against its usual month."""

from urllib.parse import quote

from api_helpers import make_account
from tx_helpers import ALEX, SAM, household, load


def spending(client, **params):
    params = {"months": 1, "end": "2026-11-30", **params}
    query = "&".join(f"{k}={quote(str(v))}" for k, v in params.items())
    r = client.get(f"/api/reports/spending?{query}")
    assert r.status_code == 200, r.text
    return r.json()


def cats(data):
    return {c["category"]: c["spending_minor"] for c in data["categories"]}


def test_spending_by_member_adds_up_to_the_household(client):
    household(client)
    whole = spending(client)
    alex = spending(client, view=f"member:{ALEX}")
    sam = spending(client, view=f"member:{SAM}")
    assert alex["view"] == f"member:{ALEX}"
    assert cats(alex)["Housing"] == 60_001 and cats(sam)["Housing"] == 40_000
    for name, total in cats(whole).items():
        assert cats(alex).get(name, 0) + cats(sam).get(name, 0) == total, name
    assert (
        alex["months"][0]["income_minor"] + sam["months"][0]["income_minor"]
        == (whole["months"][0]["income_minor"])
    )
    # The transfer into the joint account is a movement in every view, never income.
    assert whole["internal_count"] == 2 and sam["internal_count"] == 1
    assert {s["payee"] for s in sam["sources"]} == {"Clinic Ltd"}


def test_the_joint_view_counts_only_shared_accounts(client):
    household(client)
    joint = spending(client, view="joint")
    assert cats(joint) == {"Housing": 100_001, "Groceries": 3_433}
    assert joint["months"][0]["income_minor"] == 0


def test_an_unknown_view_is_a_404(client):
    assert client.get("/api/reports/spending?view=member:42").status_code == 404
    assert client.get("/api/reports/spending?view=nobody").status_code == 404


GYM = "Card Purchase Gym"


def history(client):
    """May to October: groceries vary, rent is steady, the gym stops in November. November also
    has a new category."""
    main = make_account(client, "Main", "current")
    groceries = {5: "100.00", 6: "200.01", 7: "300.00", 8: "400.00", 9: None, 10: "600.00"}
    rows = []
    for month in range(5, 11):
        rows.append((f"28/{month:02d}/2026", "2000.00", "Salary", "Received From Employer Ltd"))
        rows.append((f"02/{month:02d}/2026", "-900.00", "Housing", "Direct Debit to Landlord"))
        rows.append((f"03/{month:02d}/2026", "-30.00", "Leisure", GYM))
        if groceries[month]:
            rows.append((f"10/{month:02d}/2026", f"-{groceries[month]}", "Groceries", "Card Shop"))
    rows += [
        ("28/11/2026", "2000.00", "Salary", "Received From Employer Ltd"),
        ("02/11/2026", "-950.00", "Housing", "Direct Debit to Landlord"),
        ("10/11/2026", "-250.00", "Groceries", "Card Shop"),
        ("12/11/2026", "-45.00", "Gifts", "Card Purchase Gift Shop"),
    ]
    load(client, main, "11-11-11 11111111", rows)


def test_each_category_of_the_month_is_set_against_its_usual(client):
    history(client)
    usual = spending(client, months=12)["against_usual"]
    assert usual["month"] == "2026-11" and usual["partial"] is False
    assert usual["categories"] == [
        {
            "category": "Housing",
            "spending_minor": 95_000,
            "usual_minor": 90_000,
            "vs_usual_minor": 5_000,
        },
        # 0, 100.00, 200.01, 300.00, 400.00, 600.00 -> the middle two average to 250.00 (even)
        {
            "category": "Groceries",
            "spending_minor": 25_000,
            "usual_minor": 25_000,
            "vs_usual_minor": 0,
        },
        {"category": "Gifts", "spending_minor": 4_500, "usual_minor": 0, "vs_usual_minor": 4_500},
        # Nothing this month, but a usual: still listed, so the drop shows.
        {
            "category": "Leisure",
            "spending_minor": 0,
            "usual_minor": 3_000,
            "vs_usual_minor": -3_000,
        },
    ]


def test_another_month_can_be_chosen_and_a_partial_one_says_so(client):
    history(client)
    october = spending(client, month="2026-10")["against_usual"]
    assert october["month"] == "2026-10" and october["partial"] is False
    # May to September; September has no groceries: 0, 100.00, 200.01, 300.00, 400.00
    assert {c["category"]: c["usual_minor"] for c in october["categories"]}["Groceries"] == 20_001
    december = spending(client, month="2026-12")["against_usual"]
    assert december["partial"] is True and december["categories"][0]["spending_minor"] == 0
    assert client.get("/api/reports/spending?month=2026-13").status_code == 422
    assert client.get("/api/reports/spending?month=nov").status_code == 422


def test_the_default_month_is_the_newest_complete_one_at_or_before_end(client):
    history(client)
    # December has no statements yet, so the newest complete month before mid-December is November.
    assert spending(client, end="2026-12-15")["against_usual"]["month"] == "2026-11"


def test_fewer_than_three_months_with_money_give_no_usual(client):
    main = make_account(client, "Main", "current")
    rows = [
        ("28/10/2026", "2000.00", "Salary", "Received From Employer Ltd"),
        ("10/10/2026", "-80.00", "Groceries", "Card Shop"),
        ("28/11/2026", "2000.00", "Salary", "Received From Employer Ltd"),
        ("10/11/2026", "-90.00", "Groceries", "Card Shop"),
    ]
    load(client, main, "11-11-11 11111111", rows)
    usual = spending(client)["against_usual"]
    assert usual["categories"] == [
        {
            "category": "Groceries",
            "spending_minor": 9_000,
            "usual_minor": None,
            "vs_usual_minor": None,
        }
    ]


def test_the_usual_follows_the_view(client):
    household(client)
    usual = spending(client, view=f"member:{SAM}")["against_usual"]
    assert {c["category"]: c["spending_minor"] for c in usual["categories"]}["Housing"] == 40_000
