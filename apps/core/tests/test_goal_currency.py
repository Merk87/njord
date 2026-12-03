"""A savings goal keeps the currency it was made in; it is weighed in the general currency."""

from datetime import date


def goal(client, target="10000.00", current="1000.00"):
    year = date.today().year + 2
    r = client.post(
        "/api/goals",
        json={
            "name": "House deposit",
            "target": target,
            "target_date": f"{year}-06-30",
            "current": current,
        },
    )
    assert r.status_code == 201, r.text
    return client.get("/api/goals").json()[0]


def test_a_new_goal_is_in_the_general_currency(client):
    g = goal(client)
    assert g["goal_currency"] == "GBP" and g["currency"] == "GBP"
    assert g["goal_target_minor"] == g["target_minor"] == 1_000_000


def test_after_a_change_a_goal_keeps_its_amount_and_is_weighed_at_todays_rate(client):
    goal(client)
    client.post(
        "/api/fx-rates",
        json={"as_of": date.today().isoformat(), "base": "GBP", "quote": "EUR", "rate": "1.15"},
    )
    client.put("/api/settings/currency", json={"currency": "EUR"})
    g = client.get("/api/goals").json()[0]
    assert g["goal_currency"] == "GBP" and g["goal_target_minor"] == 1_000_000  # still £10,000
    assert g["currency"] == "EUR"
    assert g["target_minor"] == 1_150_000 and g["current_minor"] == 115_000  # weighed in euros
    assert g["rate_missing"] is False


def test_without_a_rate_a_goal_says_so_instead_of_guessing(client):
    goal(client)
    client.put("/api/settings/currency", json={"currency": "EUR"})
    g = client.get("/api/goals").json()[0]
    assert g["rate_missing"] is True and g["goal_target_minor"] == 1_000_000
    assert g["target_minor"] is None and g["on_track"] is None
