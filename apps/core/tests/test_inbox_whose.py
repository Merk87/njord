"""The Inbox asks whose statement a file is unless the file proves it (T05). Synthetic data only.

The numbered sections follow the ticket's acceptance criteria.
"""

import pytest
from api_helpers import make_account
from pdf_helpers import revolut_pdf
from test_inbox import BARCLAYS_STATEMENT, MORTGAGE, YONDER, one_person, target
from test_inbox_formats import (
    DEC,
    HARBOUR,
    HARBOUR_NOV,
    KITE,
    SAM_NOV,
    members,
    owned_by,
    payments,
    post,
    save_format,
)

from njord.accounts.service import delete_account
from njord.db import session_scope
from njord.models import Account

SAME_NAME = "Two files here are called the same. Rename one and add it again."


def revolut(month: str, days: int, opening: str, closing: str, rows: list) -> bytes:
    """A GBP Revolut statement of one month; rows are (day, description, out, in, balance)."""
    return revolut_pdf(
        [
            {
                "currency": "GBP",
                "symbol": "\xa3",
                "opening": opening,
                "closing": closing,
                "period": f"{month} 1, 2026 to {month} {days}, 2026",
                "rows": [(f"{month[:3]} {day}, 2026", *rest) for day, *rest in rows],
            }
        ]
    )


ALEX_NOV = revolut(
    "November",
    30,
    "0.00",
    "250.00",
    [(1, "Top-up", "", "300.00", "300.00"), (20, "Books", "50.00", "", "250.00")],
)


def sam_nov(paid_in="100.00", after="100.00", closing="90.00") -> bytes:
    rows = [(3, "Top-up", "", paid_in, after), (21, "Lunch", "10.00", "", closing)]
    return revolut("November", 30, "0.00", closing, rows)


def sam_dec(opening="90.00", between="75.00", closing="115.00") -> bytes:
    rows = [(4, "Cinema", "15.00", "", between), (18, "Refund", "", "40.00", closing)]
    return revolut("December", 31, opening, closing, rows)


SAM_NOVEMBER, SAM_DECEMBER = sam_nov(), sam_dec()


def one(client, data, name, assignments=None, path="preview") -> dict:
    """The only target of one file."""
    r = post(client, path, [(name, data)], assignments)
    assert r.status_code == 200, r.text
    (found,) = r.json()["files"][0]["targets"]
    return found


def bring_in(client, data, name, account_id=None) -> dict:
    """Preview, then commit with the answer and the account the preview showed."""
    key = one(client, data, name)["key"]
    answers = {} if account_id is None else {key: account_id}
    shown = one(client, data, name, answers)
    if shown["account_id"] is not None:
        answers[key] = shown["account_id"]
    done = one(client, data, name, answers, "commit")
    assert done["result"]["status"] == "imported", done["result"]
    return done


def assert_asks(t, possible: list[dict], suggested: dict | None = None):
    assert t["account_id"] is None and t["matched_by"] is None and t["error"] is None
    assert t["possible_account_ids"] == [a["id"] for a in possible]
    assert t["suggested_account_id"] == (suggested["id"] if suggested else None)
    assert set(t["possible_account_ids"]) <= {c["id"] for c in t["choices"]}
    assert t["proposal"] is not None and t["proposal"]["ref"] is None


def assert_carried(t, account: dict):
    assert t["account_id"] == account["id"] and t["matched_by"] == "balance"
    assert t["possible_account_ids"] == [] and t["suggested_account_id"] is None
    assert t["proposal"] is not None and t["proposal"]["ref"] is None


def close(client, account):
    r = client.post(f"/api/accounts/{account['id']}/close", json={"on": "2026-12-01"})
    assert r.is_success, r.text


def source_ref(app, account_id):
    with session_scope(app.state.engine) as s:
        return s.get(Account, account_id).source_ref


@pytest.fixture
def pair(client):
    alex_id, sam_id = members(client)
    return owned_by(client, "Alex Revolut", alex_id), owned_by(client, "Sam Revolut", sam_id)


@pytest.fixture
def after_alex(client, pair):
    bring_in(client, ALEX_NOV, "alex-nov.pdf", pair[0]["id"])
    return pair


@pytest.fixture
def after_sam(client, after_alex):
    done = bring_in(client, SAM_NOVEMBER, "sam-nov.pdf", after_alex[1]["id"])
    return (*after_alex, done["result"]["batch_id"])


# --- 1 and 2: a second person's first file -----------------------------------------------------


def test_1_the_second_persons_first_statement_asks(client, after_alex):
    alex, sam = after_alex
    t = one(client, SAM_NOVEMBER, "sam-nov.pdf")
    assert_asks(t, [alex, sam], sam)
    done = one(client, SAM_NOVEMBER, "sam-nov.pdf", path="commit")
    assert done["result"]["status"] == "needs account" and done["result"]["added"] == 0
    assert (payments(client, alex["id"]), payments(client, sam["id"])) == (2, 0)


def test_2_without_a_second_account_it_still_asks(client):
    alex = make_account(client, "Alex Revolut")
    bring_in(client, ALEX_NOV, "alex-nov.pdf", alex["id"])
    assert_asks(one(client, SAM_NOVEMBER, "sam-nov.pdf"), [alex])
    done = one(client, SAM_NOVEMBER, "sam-nov.pdf", path="commit")
    assert done["result"]["status"] == "needs account"
    assert payments(client, alex["id"]) == 2


def test_3_the_answer_wins_over_the_account_holding_the_reference(app, client, after_alex):
    alex, sam = after_alex
    assert source_ref(app, alex["id"]) == "Revolut GBP"
    t = one(client, SAM_NOVEMBER, "sam-nov.pdf", {"sam-nov.pdf::Revolut GBP": sam["id"]})
    assert t["account_id"] == sam["id"] and t["matched_by"] is None and t["proposal"] is None
    done = bring_in(client, SAM_NOVEMBER, "sam-nov.pdf", sam["id"])
    assert done["result"]["added"] == 2 and done["account_id"] == sam["id"]
    assert (payments(client, alex["id"]), payments(client, sam["id"])) == (2, 2)


# --- 4 to 7: the next month --------------------------------------------------------------------


def test_4_the_next_month_goes_to_the_account_it_carries_on_from(client, after_sam):
    alex, sam, _ = after_sam
    t = one(client, SAM_DECEMBER, "sam-dec.pdf")
    assert_carried(t, sam)
    assert t["summary"]["new"] == 2
    assert_carried(one(client, sam_dec("250.00", "235.00", "275.00"), "a.pdf"), alex)
    assert_asks(one(client, sam_dec("70.00", "55.00", "95.00"), "b.pdf"), [alex, sam], None)


def test_5_the_commit_takes_only_the_account_it_is_given(client, after_sam):
    _, sam, _ = after_sam
    done = one(client, SAM_DECEMBER, "sam-dec.pdf", path="commit")
    assert done["result"]["status"] == "needs account" and done["account_id"] is None
    assert payments(client, sam["id"]) == 2
    key = "sam-dec.pdf::Revolut GBP"
    done = one(client, SAM_DECEMBER, "sam-dec.pdf", {key: sam["id"]}, "commit")
    assert done["result"]["status"] == "imported" and payments(client, sam["id"]) == 4


def test_6_the_previewed_account_is_used_even_after_the_evidence_is_gone(client, after_sam):
    alex, sam, november = after_sam
    shown = one(client, SAM_DECEMBER, "sam-dec.pdf")
    assert_carried(shown, sam)
    assert client.delete(f"/api/imports/{november}").status_code == 200
    again = one(client, SAM_DECEMBER, "sam-dec.pdf")
    assert again["account_id"] is None and again["possible_account_ids"] == [alex["id"], sam["id"]]
    done = one(client, SAM_DECEMBER, "sam-dec.pdf", {shown["key"]: shown["account_id"]}, "commit")
    assert done["account_id"] == sam["id"] and done["result"]["status"] == "imported"
    assert (payments(client, alex["id"]), payments(client, sam["id"])) == (2, 2)


def test_7_two_accounts_at_the_same_balance_ask(client, after_alex):
    alex, sam = after_alex
    bring_in(client, sam_nov("260.00", "260.00", "250.00"), "sam-nov.pdf", sam["id"])
    t = one(client, sam_dec("250.00", "235.00", "275.00"), "sam-dec.pdf")
    assert t["account_id"] is None and t["matched_by"] is None
    assert t["possible_account_ids"] == [alex["id"], sam["id"]]


# --- 8: an answer that names no open account ---------------------------------------------------


@pytest.mark.parametrize("answer", ["closed", 999, 0, 2**70])
def test_8_an_answer_naming_no_open_account_is_the_question(client, after_sam, answer):
    alex, sam, _ = after_sam
    if answer == "closed":
        close(client, alex)
        answer, possible = alex["id"], [sam]
    else:
        possible = [alex, sam]
    # December carries on from Sam's account, and still asks.
    answers = {"sam-dec.pdf::Revolut GBP": answer}
    t = one(client, SAM_DECEMBER, "sam-dec.pdf", answers)
    assert t["account_id"] is None and t["matched_by"] is None and t["proposal"] is not None
    assert t["possible_account_ids"] == [a["id"] for a in possible]
    done = one(client, SAM_DECEMBER, "sam-dec.pdf", answers, "commit")
    assert done["result"]["status"] == "needs account" and done["result"]["added"] == 0
    assert (payments(client, alex["id"]), payments(client, sam["id"])) == (2, 2)


# --- 9: two files with one name ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("first", "second"),
    [("statement.pdf", "statement.pdf"), ("a" * 120 + "1.pdf", "a" * 120 + "2.pdf")],
)
def test_9_files_with_the_same_name_are_left_out(client, pair, first, second):
    alex, sam = pair
    files = [(first, ALEX_NOV), (second, SAM_NOVEMBER)]
    answers = {f"{first[:120]}::Revolut GBP": alex["id"]}
    for path in ("preview", "commit"):
        body = post(client, path, files, answers).json()
        found = [t for f in body["files"] for t in f["targets"]]
        assert len(found) == 2
        for t in found:
            assert t["error"] == SAME_NAME and t["account_id"] is None
            assert t["possible_account_ids"] == [] and t["suggested_account_id"] is None
            if path == "commit":
                assert t["result"]["status"] == "blocked"
                assert t["result"]["message"] == SAME_NAME
    assert (payments(client, alex["id"]), payments(client, sam["id"])) == (0, 0)


# --- 10 and 11: a saved format -----------------------------------------------------------------


def harbour(client, sam_bank: str | None = None) -> tuple[dict, dict]:
    alex_id, sam_id = members(client)
    alex = owned_by(client, "Alex Current", alex_id)
    if sam_bank is None:
        sam = owned_by(client, "Sam Current", sam_id)
    else:
        inst = client.post("/api/institutions", json={"name": sam_bank}).json()
        r = client.post(
            "/api/accounts",
            json={
                "institution_id": inst["id"],
                "name": "Sam Current",
                "type": "current",
                "currency": "GBP",
                "owners": [{"member_id": sam_id, "share_bp": 10000}],
            },
        )
        assert r.status_code == 201, r.text
        sam = r.json()
    save_format(client, HARBOUR_NOV, HARBOUR, "Harbour")
    bring_in(client, HARBOUR_NOV, "alex.csv", alex["id"])
    return alex, sam


def test_10_a_saved_format_asks_once_and_then_carries_on(client):
    alex, sam = harbour(client)
    assert_asks(one(client, SAM_NOV, "sam.csv"), [alex])
    bring_in(client, SAM_NOV, "sam.csv", sam["id"])
    assert_carried(one(client, DEC, "dec.csv"), sam)


def test_11_an_account_at_the_formats_bank_is_possible(client):
    alex, sam = harbour(client, sam_bank="harbour")
    assert_asks(one(client, SAM_NOV, "sam.csv"), [alex, sam], sam)


# --- 12: a card --------------------------------------------------------------------------------


def test_12_a_yonder_csv_asks_every_month(client):
    card = make_account(client, "Yonder card", "credit_card")
    assert_asks(one(client, YONDER.encode(), "nov.csv"), [card], card)
    bring_in(client, YONDER.encode(), "nov.csv", card["id"])
    december = YONDER.replace("2026-11-14", "2026-12-14").encode()
    assert_asks(one(client, december, "dec.csv"), [card], card)


# --- 13 and 14: references that name no account ------------------------------------------------


def kite(wording: str, amount: str) -> bytes:
    return f"Date,Account,Description,Amount\n03/11/2026,{wording},Cinema,{amount}\n".encode()


@pytest.mark.parametrize("wording", ["Current", "Current 2026"])
def test_13_a_shared_wording_never_picks_an_account_nor_blocks_a_new_one(app, client, wording):
    _, sam_id = members(client)
    alex = make_account(client, "Alex Current", currency="EUR")
    save_format(client, kite(wording, "-1.00"), KITE, "Kite")
    bring_in(client, kite(wording, "-12.50"), "alex.csv", alex["id"])
    assert source_ref(app, alex["id"]) == wording
    t = one(client, kite(wording, "-8.20"), "sam.csv")
    assert t["account_id"] is None and t["matched_by"] is None
    assert t["possible_account_ids"] == [alex["id"]]
    r = client.post(
        "/api/inbox/accounts",
        json=t["proposal"] | {"owners": [{"member_id": sam_id, "share_bp": 10000}]},
    )
    assert r.status_code == 201, r.text
    made = r.json()["id"]
    assert source_ref(app, made) is None
    done = bring_in(client, kite(wording, "-8.20"), "sam.csv", made)
    assert done["account_id"] == made
    assert (payments(client, alex["id"]), payments(client, made)) == (1, 1)


@pytest.mark.parametrize("cell", ["", "Current"])
def test_14_a_barclays_csv_naming_no_account_offers_the_barclays_accounts(client, cell):
    first = make_account(client, "Barclays Alex")
    second = make_account(client, "Barclays Sam")
    make_account(client, "Barclays Dollars", currency="USD")
    make_account(client, "Barclays Saver", "savings")
    make_account(client, "Monzo")
    close(client, make_account(client, "Barclays Old"))
    data = f"Number,Date,Account,Amount,Subcategory,Memo\n1,15/11/2026,{cell},-12.50,Food,TESCO\n"
    t = one(client, data.encode(), "b.csv")
    assert t["account_id"] is None
    assert t["possible_account_ids"] == [first["id"], second["id"]]


# --- 15: what names its account is unchanged ---------------------------------------------------

REF = "20-00-00 12345678"


def barclays_csv(day: str, amount: str) -> bytes:
    return (
        f"Number,Date,Account,Amount,Subcategory,Memo\n1,{day}/11/2026,{REF},{amount},Food,TESCO\n"
    ).encode()


def assert_unchanged(t, account_id):
    assert t["account_id"] == account_id and t["matched_by"] is None and t["proposal"] is None
    assert t["suggested_account_id"] is None and t["possible_account_ids"] == []


@pytest.mark.parametrize("data", [BARCLAYS_STATEMENT, barclays_csv("15", "-1.00")])
def test_15_a_file_with_its_account_number_finds_it_even_when_closed(client, data):
    acct = make_account(client, "Barclays Pay")
    name = "jan.pdf" if data.startswith(b"%PDF-") else "jan.csv"
    bring_in(client, data, name, acct["id"])
    assert_unchanged(one(client, data, name), acct["id"])
    close(client, acct)
    assert_unchanged(one(client, data, name), acct["id"])


def test_15_a_mortgage_summary_is_unchanged(client):
    home = make_account(client, "Barclays Home", "mortgage")
    assert_unchanged(one(client, MORTGAGE, "m.pdf"), home["id"])


def test_15_the_second_file_of_a_new_account_follows_the_first(client):
    acct = make_account(client, "Barclays Pay")
    files = [("a.csv", barclays_csv("15", "-1.00")), ("b.csv", barclays_csv("16", "-2.00"))]
    answers = {f"a.csv::{REF}": acct["id"]}
    shown = target(post(client, "preview", files, answers).json(), "b.csv")
    assert shown["account_id"] is None and shown["possible_account_ids"] == []
    body = post(client, "commit", files, answers).json()
    assert [target(body, n)["result"]["status"] for n in ("a.csv", "b.csv")] == ["imported"] * 2
    assert payments(client, acct["id"]) == 2


# --- 16: a household of one --------------------------------------------------------------------


@pytest.fixture
def alone(app, client):
    one_person(app)
    assert len(members(client)) == 1


def test_16_one_person_a_revolut_statement_goes_to_the_only_account(client, alone):
    acct = make_account(client, "Alex Revolut")
    assert_unchanged(one(client, ALEX_NOV, "a.pdf"), acct["id"])


def test_16_one_person_a_yonder_csv_goes_to_the_only_card(client, alone):
    card = make_account(client, "Yonder card", "credit_card")
    assert_unchanged(one(client, YONDER.encode(), "y.csv"), card["id"])


def test_16_one_person_a_second_harbour_csv_follows_the_first(client, alone):
    acct = make_account(client, "Joint Savings")
    save_format(client, HARBOUR_NOV, HARBOUR, "Harbour")
    answers = {"nov.csv::": acct["id"]}
    done = one(client, HARBOUR_NOV, "nov.csv", answers, "commit")
    assert done["result"]["status"] == "imported"
    t = one(client, DEC, "dec.csv")
    assert t["account_id"] == acct["id"] and t["matched_by"] == "format"
    assert t["proposal"] is not None and t["suggested_account_id"] is None
    assert t["possible_account_ids"] == []
    done = one(client, DEC, "dec.csv", path="commit")
    assert done["result"]["status"] == "imported"


# --- T07: a commit never lands in an account the preview did not show --------------------------

SAM_KEY = "sam-nov.pdf::Revolut GBP"


@pytest.mark.parametrize("through", ["route", "service"])
def test_t07_1_a_new_account_never_takes_a_deleted_accounts_answer(
    app, client, after_alex, through
):
    _, sam = after_alex  # Sam's account has the highest id
    shown = one(client, SAM_NOVEMBER, "sam-nov.pdf", {SAM_KEY: sam["id"]})
    assert shown["account_id"] == sam["id"]
    if through == "route":
        assert client.delete(f"/api/accounts/{sam['id']}").status_code == 204
    else:
        with session_scope(app.state.engine) as s:
            delete_account(s, sam["id"])
    other = owned_by(client, "Alex Second Revolut", members(client)[0])

    done = one(client, SAM_NOVEMBER, "sam-nov.pdf", {SAM_KEY: sam["id"]}, "commit")

    assert done["account_id"] is None and done["result"]["status"] == "needs account"
    assert other["id"] != sam["id"] and payments(client, other["id"]) == 0
    assert other["id"] in done["possible_account_ids"] + [c["id"] for c in done["choices"]]


@pytest.mark.parametrize("then_closed", [False, True])
def test_t07_2_the_answer_holds_after_the_household_becomes_one_person(
    app, client, after_alex, then_closed
):
    alex, sam = after_alex
    assert source_ref(app, alex["id"]) == "Revolut GBP"
    shown = one(client, SAM_NOVEMBER, "sam-nov.pdf", {SAM_KEY: sam["id"]})
    assert shown["account_id"] == sam["id"]
    r = client.put(
        f"/api/accounts/{sam['id']}/owners",
        json={"owners": [{"member_id": members(client)[0], "share_bp": 10000}]},
    )
    assert r.is_success, r.text
    if then_closed:
        close(client, sam)
    one_person(app)

    done = one(client, SAM_NOVEMBER, "sam-nov.pdf", {SAM_KEY: sam["id"]}, "commit")

    if then_closed:
        assert done["account_id"] is None and done["result"]["status"] == "needs account"
        assert (payments(client, alex["id"]), payments(client, sam["id"])) == (2, 0)
    else:
        assert done["account_id"] == sam["id"] and done["result"]["status"] == "imported"
        assert (payments(client, alex["id"]), payments(client, sam["id"])) == (2, 2)
