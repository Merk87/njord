"""A file with several parts, only some of them imported: the rest can still go in, and a part
settled by an earlier import is left alone. Synthetic data only."""

import json

from api_helpers import make_account
from pdf_helpers import revolut_pdf
from test_inbox import one_person
from test_inbox_formats import imports, members, owned_by, payments

NAME = "dec.pdf"
GBP, EUR = f"{NAME}::Revolut GBP", f"{NAME}::Revolut EUR"


def part(currency: str, symbol: str) -> dict:
    return {
        "currency": currency,
        "symbol": symbol,
        "opening": "0.00",
        "closing": "60.00",
        "period": "December 1, 2026 to December 31, 2026",
        "rows": [
            ("Dec 3, 2026", "Top-up", "", "100.00", "100.00"),
            ("Dec 9, 2026", "Books", "40.00", "", "60.00"),
        ],
    }


FILE = revolut_pdf([part("GBP", "\xa3"), part("EUR", "\u20ac")])


def send(client, path, assignments=None, skip=None):
    data = {"assignments": json.dumps(assignments or {})}
    if skip is not None:
        data["skip"] = skip if isinstance(skip, str) else json.dumps(skip)
    files = [("files", (NAME, FILE, "application/pdf"))]
    return client.post(f"/api/inbox/{path}", files=files, data=data)


def targets(response) -> dict:
    assert response.status_code == 200, response.text
    return {t["key"]: t for t in response.json()["files"][0]["targets"]}


def test_the_part_left_waiting_goes_in_later_and_the_first_is_untouched(client):
    _, sam = members(client)
    pounds = owned_by(client, "Sam Revolut", sam)["id"]
    first = targets(send(client, "commit", {GBP: pounds}))
    assert first[GBP]["result"]["status"] == "imported"
    assert first[EUR]["result"]["status"] == "needs account"
    euros = make_account(client, "Sam Revolut euros", "current", currency="EUR")["id"]
    second = targets(send(client, "commit", {EUR: euros}, [GBP]))
    assert list(second) == [EUR] and second[EUR]["result"]["status"] == "imported"
    assert payments(client, pounds) == payments(client, euros) == 2


def test_a_part_undone_goes_in_again_only_when_it_is_asked_for(app, client):
    one_person(app)  # nothing is asked: both parts would find their account by themselves
    pounds = make_account(client, "Revolut pounds", "current")["id"]
    euros = make_account(client, "Revolut euros", "current", currency="EUR")["id"]
    targets(send(client, "commit"))
    batch = imports(client, pounds)[0]["batch_id"]
    assert client.delete(f"/api/imports/{batch}").status_code == 200
    assert (payments(client, pounds), payments(client, euros)) == (0, 2)
    targets(send(client, "commit", skip=[GBP]))
    assert payments(client, pounds) == 0
    again = targets(send(client, "commit", skip=[EUR]))
    assert again[GBP]["result"]["added"] == 2
    assert (payments(client, pounds), payments(client, euros)) == (2, 2)


def test_the_skip_field_must_be_a_list_of_keys(client):
    for bad in ("{", "{}", "[1]"):
        assert send(client, "commit", skip=bad).status_code in (400, 422)
