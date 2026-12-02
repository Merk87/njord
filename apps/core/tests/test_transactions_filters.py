"""GET /transactions: text search over description and payee, an exact category, the payments
that still need a category, and the payee and account name on each row."""

from urllib.parse import quote

from api_helpers import make_account
from tx_helpers import load


def listing(client, **params):
    query = "&".join(f"{k}={quote(str(v))}" for k, v in params.items())
    r = client.get(f"/api/transactions?{query}")
    assert r.status_code == 200, r.text
    return r.json()


def setup(client):
    main = make_account(client, "Main", "current")
    other = make_account(client, "Other", "current")
    load(
        client,
        main,
        "11-11-11 11111111",
        [
            ("03/11/2026", "-12.00", "Groceries", "Card Purchase CORNER   GROCER 1234"),
            ("04/11/2026", "-8.00", "Groceries", "Card Purchase Fresco"),
            ("05/11/2026", "-30.00", "", "Card Purchase Pixel Fix Repairs"),
            ("06/11/2026", "-9.00", "", "Card Purchase Hollow Garden Centre"),
            ("07/10/2026", "-5.00", "", "Card Purchase Hollow Garden Centre"),
            ("08/11/2026", "2000.00", "Salary", "Received From Employer Ltd"),
        ],
    )
    load(client, other, "22-22-22 22222222", [("09/11/2026", "-4.00", "Groceries", "Fresco")])
    rows = listing(client, q="pixel")["items"]
    r = client.put(f"/api/transactions/{rows[0]['id']}", json={"excluded": True})
    assert r.status_code == 200
    return main, other


def test_each_row_carries_its_payee_and_account_name(client):
    main, _ = setup(client)
    item = listing(client, account_id=main["id"], limit=1)["items"][0]
    assert item["payee"] == "Employer Ltd" and item["account_name"] == "Main"
    assert {"id", "account_id", "description", "category", "excluded"} <= set(item)


def test_q_finds_text_in_the_description_or_the_payee_in_any_case(client):
    setup(client)
    fresco = listing(client, q="FRESCO")
    assert fresco["total"] == 2 and {i["account_name"] for i in fresco["items"]} == {
        "Main",
        "Other",
    }
    # The payee name squeezes the spaces and drops the number; the description does not.
    grocer = listing(client, q="corner grocer")
    assert grocer["total"] == 1 and grocer["items"][0]["payee"] == "CORNER GROCER"
    assert listing(client, q="nothing like this")["total"] == 0


def test_q_combines_with_the_other_filters_and_pages_honestly(client):
    main, other = setup(client)
    assert listing(client, q="fresco", account_id=other["id"])["total"] == 1
    assert listing(client, q="garden", month="2026-10")["total"] == 1
    page = listing(client, q="e", limit=2, offset=1)
    assert page["total"] == 7 and len(page["items"]) == 2


def test_category_is_an_exact_match(client):
    setup(client)
    groceries = listing(client, category="Groceries")
    assert groceries["total"] == 3 and {i["category"] for i in groceries["items"]} == {"Groceries"}
    assert listing(client, category="groceries")["total"] == 0


def test_needs_category_keeps_payments_without_one_that_are_not_left_out(client):
    setup(client)
    needs = listing(client, needs_category="true")
    assert needs["total"] == 2  # the garden centre twice; the excluded repair is left out
    assert {i["payee"] for i in needs["items"]} == {"Hollow Garden Centre"}
    assert listing(client, needs_category="true", month="2026-11")["total"] == 1


def test_the_text_and_category_filters_are_capped(client):
    assert client.get("/api/transactions?q=" + "x" * 101).status_code == 422
    assert client.get("/api/transactions?q=").status_code == 422
    assert client.get("/api/transactions?category=" + "x" * 81).status_code == 422
