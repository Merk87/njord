"""A year of two people's statements asks once each (T06, SC-002 and SC-004). Synthetic data only."""

from calendar import month_abbr, month_name, monthrange

import pytest
from pdf_helpers import revolut_pdf
from test_inbox_formats import members, owned_by, payments, post

# A past year, so that no statement is dated after the day the test runs.
YEAR = 2025
MONTHS = range(1, 13)
READS = ("/api/accounts", "/api/transactions?limit=1000", "/api/reports/overview")


def statement(month: int, opening: int, closing: int, paid: bool = True) -> bytes:
    """One person's GBP Revolut statement of a month, in whole pounds: a top-up on day 5 and a
    lunch of 10.00 on day 20, or no payment at all."""
    rows = []
    if paid:
        name, top_up = month_abbr[month], closing - opening + 10
        rows = [
            (f"{name} 5, {YEAR}", "Top-up", "", f"{top_up}.00", f"{closing + 10}.00"),
            (f"{name} 20, {YEAR}", "Lunch", "10.00", "", f"{closing}.00"),
        ]
    days = monthrange(YEAR, month)[1]
    return revolut_pdf(
        [
            {
                "currency": "GBP",
                "symbol": "\xa3",
                "opening": f"{opening}.00",
                "closing": f"{closing}.00",
                "period": f"{month_name[month]} 1, {YEAR} to {month_name[month]} {days}, {YEAR}",
                "rows": rows,
            }
        ]
    )


def one(client, data, name, assignments=None, path="preview") -> dict:
    r = post(client, path, [(name, data)], assignments)
    assert r.status_code == 200, r.text
    (found,) = r.json()["files"][0]["targets"]
    return found


@pytest.fixture
def pair(client):
    alex_id, sam_id = members(client)
    return owned_by(client, "Alex Revolut", alex_id), owned_by(client, "Sam Revolut", sam_id)


@pytest.mark.parametrize("quiet", [None, 6], ids=["every month", "none for Sam in June"])
def test_a_year_of_statements_asks_once_each(client, pair, quiet):
    alex, sam = pair
    people = (("alex", alex, 1000), ("sam", sam, 2000))
    closed = {"alex": 0, "sam": 0}  # both open January at 0.00
    january, questions = {}, []

    for month in MONTHS:
        for person, account, base in people:
            paid = not (person == "sam" and month == quiet)
            closing = base + month if paid else closed[person]
            data = statement(month, closed[person], closing, paid)
            name = f"{person}-{month:02}.pdf"

            shown = one(client, data, name)
            answers = {}
            if shown["account_id"] is None:
                questions.append((person, month))
                answers = {shown["key"]: account["id"]}
                shown = one(client, data, name, answers)
            elif month > 1:
                assert shown["matched_by"] == "balance", (person, month)
            closed[person] = closing
            if month == 1:
                january[name] = data
            assert shown["account_id"] == account["id"], (person, month)
            if not paid:
                # A statement with nothing new is previewed and not imported.
                assert shown["summary"].get("new", 0) == 0
                continue

            answers[shown["key"]] = shown["account_id"]
            done = one(client, data, name, answers, "commit")
            assert done["result"]["status"] == "imported", (person, month, done["result"])
            assert done["account_id"] == account["id"]
            assert done["result"]["added"] == 2

    assert questions == [("alex", 1), ("sam", 1)]
    sam_payments = 22 if quiet else 24
    assert payments(client, alex["id"]) == 24
    assert payments(client, sam["id"]) == sam_payments

    before = [client.get(url).json() for url in READS]
    for name, data in january.items():
        one(client, data, name)
    assert [client.get(url).json() for url in READS] == before
