"""GET /search: accounts, payees, categories and pages by plain text, at most five of each."""

from api_helpers import make_account
from tx_helpers import load


def search(client, q):
    r = client.get("/api/search", params={"q": q})
    assert r.status_code == 200, r.text
    return r.json()


def setup(client):
    main = make_account(client, "Everyday Current", "current")  # at "Bank Everyday Current"
    load(
        client,
        main,
        "11-11-11 11111111",
        [
            ("03/11/2026", "-12.00", "Groceries", "Card Purchase Fresco"),
            ("04/11/2026", "-8.00", "Groceries", "Card Purchase Fresco"),
            ("05/11/2026", "-3.00", "", "Card Purchase Fresh Fields"),
        ],
    )
    r = client.put(
        "/api/categories/rules", json={"payee": "Fresh Fields", "category": "Fresh food"}
    )
    assert r.status_code == 200
    return main


def test_everything_is_found_by_plain_text_in_any_case(client):
    main = setup(client)
    found = search(client, "FRE")
    assert found["payees"] == [
        {"id": "Fresco", "label": "Fresco"},  # more payments first
        {"id": "Fresh Fields", "label": "Fresh Fields"},
    ]
    assert found["categories"] == [{"id": "Fresh food", "label": "Fresh food"}]
    assert found["accounts"] == [] and found["pages"] == []
    accounts = search(client, "everyday")["accounts"]
    assert accounts == [
        {"id": main["id"], "label": "Everyday Current", "detail": "Bank Everyday Current"}
    ]
    assert search(client, "groc")["categories"] == [{"id": "Groceries", "label": "Groceries"}]


def test_an_account_is_found_by_its_institution(client):
    inst = client.post("/api/institutions", json={"name": "Harbour Savings"}).json()
    members = client.get("/api/members").json()
    acct = client.post(
        "/api/accounts",
        json={
            "institution_id": inst["id"],
            "name": "Rainy Day",
            "type": "savings",
            "currency": "GBP",
            "owners": [{"member_id": members[0]["id"], "share_bp": 10000}],
        },
    ).json()
    assert search(client, "harbour")["accounts"] == [
        {"id": acct["id"], "label": "Rainy Day", "detail": "Harbour Savings"}
    ]


def test_pages_come_from_a_fixed_list_with_their_paths(client):
    assert search(client, "flow")["pages"] == [{"id": "/flow", "label": "Money flow"}]
    assert search(client, "plan")["pages"] == [
        {"id": "/plan", "label": "Plan"},  # a match at the start comes first
        {"id": "/cash-plan", "label": "Cash plan"},
    ]
    assert {p["id"] for p in search(client, "s")["pages"]} <= {
        "/accounts",
        "/transactions",
        "/transactions/spending",
        "/settings",
        "/cash-plan",
    }


def test_at_most_five_of_each(client):
    main = make_account(client, "Main", "current")
    rows = [
        (f"0{d}/11/2026", "-1.00", "", f"Card Purchase Shop {chr(65 + d)}") for d in range(1, 9)
    ]
    load(client, main, "11-11-11 11111111", rows)
    assert len(search(client, "shop")["payees"]) == 5


def test_the_text_is_one_to_a_hundred_characters_and_needs_a_session(client, anon):
    assert client.get("/api/search?q=").status_code == 422
    assert client.get("/api/search").status_code == 422
    assert client.get("/api/search", params={"q": "x" * 101}).status_code == 422
    assert anon.get("/api/search?q=a").status_code == 401
