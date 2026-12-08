"""A saved format imports a bank's CSV like a built-in one, balances included."""

from datetime import date
from pathlib import Path

import pytest
from api_helpers import make_account
from sqlalchemy import select

from njord.db import session_scope
from njord.imports import transactions as tx
from njord.imports.any_csv import read_any_csv
from njord.imports.formats import Mapping, save_format
from njord.imports.snapshot_csv import ImportFormatError
from njord.ledger.snapshots import add_snapshot
from njord.models import BalanceSnapshot, BankTransaction, ImportBatch

FIXTURES = Path(__file__).parent / "fixtures" / "synthetic" / "csv"

HARBOUR = {
    "date": "Date",
    "date_order": "dmy",
    "description": ["Description"],
    "amount": {"money_in": "Paid in", "money_out": "Paid out"},
    "balance": "Balance",
}
KITE_CARD = {
    "date": "Date",
    "description": ["Merchant"],
    "amount": {"signed": "Amount", "flip": True},  # a card file lists spending as positive
    "balance": "Balance",
    "balance_owed": True,
}


def read(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def store(app, name: str, mapping: dict, bank: str) -> int:
    csv = read_any_csv(read(name))
    with session_scope(app.state.engine) as s:
        return save_format(s, bank, csv, Mapping.for_header(mapping, csv.header), None).id


def run(app, account_id: int, name: str, profile="auto", file_account=None, commit=True):
    with session_scope(app.state.engine) as s:
        data = read(name)
        if not commit:
            return tx.preview(s, data, account_id, profile, file_account)
        return tx.commit_detailed(s, data, account_id, profile, None, file_account, name)


def snapshots(app, account_id: int) -> list[tuple[date, int, str]]:
    with session_scope(app.state.engine) as s:
        return [
            (r.as_of, r.amount_minor, r.source)
            for r in s.scalars(
                select(BalanceSnapshot)
                .where(BalanceSnapshot.account_id == account_id)
                .order_by(BalanceSnapshot.as_of)
            )
        ]


def test_a_saved_format_imports_like_a_built_in_one(client, app):
    acct = make_account(client, "Current", "current")
    fid = store(app, "harbour_split.csv", HARBOUR, "Harbour")
    pre = run(app, acct["id"], "harbour_split.csv", commit=False)
    assert pre.profile == f"format:{fid}"
    assert pre.counts == {"new": 6, "duplicate": 0, "error": 0} and pre.can_commit
    first = run(app, acct["id"], "harbour_split.csv")
    assert first.added == 6
    again = run(app, acct["id"], "harbour_split.csv")
    assert again.added == 0
    with session_scope(app.state.engine) as s:
        batch = s.scalar(select(ImportBatch))
        assert batch.parser == f"tx_format:{fid}/1"
        assert batch.account_id == acct["id"] and batch.file_name == "harbour_split.csv"
        rows = list(s.scalars(select(BankTransaction).order_by(BankTransaction.posted_on)))
        assert [r.amount_minor for r in rows][:3] == [250000, -4560, 20000]
        assert rows[0].description == "SALARY NORTHWIND LTD"
        assert all(r.import_batch_id == batch.id and r.row_key for r in rows)
        assert s.scalar(select(ImportBatch.id).where(ImportBatch.id != batch.id)) is None


def test_an_explicit_format_profile_picks_the_format(client, app):
    acct = make_account(client, "Current", "current")
    fid = store(app, "harbour_split.csv", HARBOUR, "Harbour")
    assert run(app, acct["id"], "harbour_split.csv", f"format:{fid}").added == 6
    with pytest.raises(ImportFormatError, match="unknown format"):
        run(app, acct["id"], "harbour_split.csv", f"format:{fid + 1}")
    with pytest.raises(ImportFormatError, match="unknown format"):
        run(app, acct["id"], "harbour_split.csv", "format:abc")
    # A format whose header is not the file's.
    other = store(
        app,
        "kite_card.csv",
        KITE_CARD,
        "Kite",
    )
    with pytest.raises(ImportFormatError, match="not Kite's"):
        run(app, acct["id"], "harbour_split.csv", f"format:{other}")


def test_balances_recorded_except_the_newest_day(client, app):
    acct = make_account(client, "Current", "current")
    store(app, "harbour_split.csv", HARBOUR, "Harbour")
    done = run(app, acct["id"], "harbour_split.csv")
    assert done.balance_note is None and done.balances_recorded == 5
    assert snapshots(app, acct["id"]) == [
        (date(2026, 11, 1), 320000, "statement"),
        (date(2026, 11, 3), 315440, "statement"),
        (date(2026, 11, 14), 335440, "statement"),
        (date(2026, 11, 15), 321240, "statement"),
        (date(2026, 11, 21), 320860, "statement"),
    ]
    with session_scope(app.state.engine) as s:
        batch = s.scalar(select(ImportBatch))
        assert {r.import_batch_id for r in s.scalars(select(BalanceSnapshot))} == {batch.id}
    # Importing the same file again records the same balances once.
    assert run(app, acct["id"], "harbour_split.csv").added == 0
    assert len(snapshots(app, acct["id"])) == 5


def test_a_newest_first_file_closes_each_day_on_its_first_row(client, app):
    acct = make_account(client, "Current", "current")
    text = (
        b"Date,Description,Amount,Balance\n"
        b"03/11/2026,Latest,-5.00,90.00\n"
        b"02/11/2026,Second that day,-5.00,95.00\n"
        b"02/11/2026,First that day,-5.00,100.00\n"
        b"01/11/2026,Opening,105.00,105.00\n"
    )
    csv = read_any_csv(text)
    mapping = {
        "date": "Date",
        "description": ["Description"],
        "amount": {"signed": "Amount", "flip": False},
        "balance": "Balance",
    }
    with session_scope(app.state.engine) as s:
        save_format(s, "Northbank", csv, Mapping.for_header(mapping, csv.header), None)
        done = tx.commit_detailed(s, text, acct["id"], "auto", None)
    assert done.added == 4 and done.balances_recorded == 2
    assert snapshots(app, acct["id"]) == [
        (date(2026, 11, 1), 10500, "statement"),
        (date(2026, 11, 2), 9500, "statement"),
    ]


def test_a_conflicting_balance_skips_that_day_with_a_note(client, app):
    acct = make_account(client, "Current", "current")
    store(app, "harbour_split.csv", HARBOUR, "Harbour")
    with session_scope(app.state.engine) as s:
        add_snapshot(s, acct["id"], date(2026, 11, 14), 111111, "manual")
    pre = run(app, acct["id"], "harbour_split.csv", commit=False)
    assert pre.warnings == []  # a balance skipped is a note, never a warning
    assert pre.balance_note == (
        "Njord will not record the balance for 2026-11-14: a different one is already stored "
        "for that day."
    )
    done = run(app, acct["id"], "harbour_split.csv")
    assert done.added == 6 and done.balances_recorded == 4
    assert done.balance_note == (
        "The balance for 2026-11-14 was not recorded: a different one is already stored for "
        "that day."
    )
    days = {d: (a, src) for d, a, src in snapshots(app, acct["id"])}
    assert days[date(2026, 11, 14)] == (111111, "manual")
    assert len(days) == 5 and date(2026, 11, 3) in days


@pytest.mark.parametrize(
    "account_type, mapping", [("current", KITE_CARD), ("credit_card", HARBOUR)]
)
def test_no_balances_when_the_check_fails_or_kind_mismatches(client, app, account_type, mapping):
    acct = make_account(client, "Account", account_type)
    name = "kite_card.csv" if mapping is KITE_CARD else "harbour_split.csv"
    store(app, name, mapping, "Bank")
    done = run(app, acct["id"], name)
    assert done.added > 0 and done.balances_recorded == 0
    assert done.balance_note.startswith("Balances were not recorded: ")
    assert snapshots(app, acct["id"]) == []


def test_no_balances_when_the_balances_do_not_add_up(client, app):
    acct = make_account(client, "Current", "current")
    text = read("harbour_split.csv").replace(b"3354.40", b"3354.41")
    csv = read_any_csv(text)
    with session_scope(app.state.engine) as s:
        save_format(s, "Harbour", csv, Mapping.for_header(HARBOUR, csv.header), None)
        done = tx.commit_detailed(s, text, acct["id"], "auto", None)
    assert done.added == 6 and done.balances_recorded == 0
    assert done.balance_note == (
        "Balances were not recorded: 2 rows do not add up with the balance column."
    )
    assert snapshots(app, acct["id"]) == []


def test_card_balances_are_stored_owed_positive(client, app):
    acct = make_account(client, "Card", "credit_card")
    store(app, "kite_card.csv", KITE_CARD, "Kite")
    done = run(app, acct["id"], "kite_card.csv")
    assert done.added == 4 and done.balance_note is None
    assert snapshots(app, acct["id"]) == [
        (date(2026, 11, 3), 1250, "statement"),
        (date(2026, 11, 9), 2070, "statement"),
        (date(2026, 11, 15), 6570, "statement"),
    ]


def test_a_format_without_a_balance_column_notes_it_and_warns_of_nothing(client, app):
    acct = make_account(client, "Current", "current")
    store(app, "harbour_split.csv", {**HARBOUR, "balance": None}, "Harbour")
    pre = run(app, acct["id"], "harbour_split.csv", commit=False)
    assert pre.warnings == [] and pre.can_commit
    assert pre.balance_note == (
        "Njord will not record balances from this file: this file has no balance column."
    )
    done = run(app, acct["id"], "harbour_split.csv")
    assert done.added == 6 and done.balances_recorded == 0
    assert done.balance_note == "Balances were not recorded: this file has no balance column."


def test_unknown_header_raises_unknown_csv(client, app):
    acct = make_account(client, "Current", "current")
    with session_scope(app.state.engine) as s, pytest.raises(tx.UnknownCsv) as caught:
        tx.preview(s, read("harbour_split.csv"), acct["id"])
    assert caught.value.formats == []
    assert caught.value.csv.header == ["Date", "Description", "Paid in", "Paid out", "Balance"]
    assert isinstance(caught.value, ImportFormatError)
    with session_scope(app.state.engine) as s, pytest.raises(tx.UnknownCsv):
        tx.file_refs(read("harbour_split.csv"), s)
    with pytest.raises(tx.UnknownCsv):
        tx.file_refs(read("harbour_split.csv"))


def test_two_formats_for_one_header_need_a_choice(client, app):
    acct = make_account(client, "Current", "current")
    first = store(app, "harbour_split.csv", HARBOUR, "Harbour")
    second = store(app, "harbour_split.csv", HARBOUR, "Harbour Two")
    with session_scope(app.state.engine) as s, pytest.raises(tx.UnknownCsv) as caught:
        tx.commit(s, read("harbour_split.csv"), acct["id"], "auto", None)
    assert [f.id for f in caught.value.formats] == [first, second]
    with session_scope(app.state.engine) as s:
        assert tx.file_refs(read("harbour_split.csv"), s, second) == (f"format:{second}", [])
        assert tx.commit(s, read("harbour_split.csv"), acct["id"], f"format:{second}", None)[1] == 6


def test_the_account_column_feeds_file_refs_and_splits_the_file(client, app):
    acct = make_account(client, "Current", "current")
    text = (
        b"Date,Details,Amount,Account\n"
        b"01/11/2026,One,-1.00,20-00-00 11111111\n"
        b"02/11/2026,Two,-2.00,20-00-00 22222222\n"
        b"03/11/2026,Three,-3.00,20-00-00 11111111\n"
    )
    csv = read_any_csv(text)
    mapping = {
        "date": "Date",
        "description": ["Details"],
        "amount": {"signed": "Amount", "flip": False},
        "account": "Account",
    }
    with session_scope(app.state.engine) as s:
        fid = save_format(s, "Northbank", csv, Mapping.for_header(mapping, csv.header), None).id
        assert tx.file_refs(text, s) == (
            f"format:{fid}",
            ["20-00-00 11111111", "20-00-00 22222222"],
        )
        pre = tx.preview(s, text, acct["id"])
        assert pre.needs_account_choice and [a.value for a in pre.file_accounts] == [
            "20-00-00 11111111",
            "20-00-00 22222222",
        ]
        done = tx.commit_detailed(s, text, acct["id"], "auto", None, "20-00-00 11111111")
    assert done.added == 2
    assert done.balance_note == "Balances were not recorded: this file has no balance column."


def test_a_format_in_another_currency_needs_a_matching_account(client, app):
    usd = make_account(client, "Dollars", "current", "USD")
    store(app, "harbour_split.csv", HARBOUR, "Harbour")
    with session_scope(app.state.engine) as s, pytest.raises(ImportFormatError, match="GBP"):
        tx.preview(s, read("harbour_split.csv"), usd["id"])


BARCLAYS = (
    b"Number,Date,Account,Amount,Subcategory,Memo\r\n"
    b"1,15/11/2026,20-00-00 12345678,-12.50,Groceries,TESCO\r\n"
)


def test_a_built_in_profile_still_wins_over_a_stored_format(client, app):
    acct = make_account(client, "Current", "current")
    csv = read_any_csv(BARCLAYS)
    mapping = {
        "date": "Date",
        "description": ["Memo"],
        "amount": {"signed": "Amount", "flip": False},
    }
    with session_scope(app.state.engine) as s:
        save_format(s, "Lookalike", csv, Mapping.for_header(mapping, csv.header), None)
        assert tx.file_refs(BARCLAYS, s) == ("barclays", ["20-00-00 12345678"])
        pre = tx.preview(s, BARCLAYS, acct["id"])
        assert pre.profile == "barclays" and pre.warnings == []


def test_a_barclays_file_that_is_not_utf8_is_not_offered_for_mapping(client, app):
    acct = make_account(client, "Current", "current")
    data = BARCLAYS.replace(b"TESCO", b"TESCO \xa3")
    with session_scope(app.state.engine) as s:
        with pytest.raises(ImportFormatError, match="not valid UTF-8") as caught:
            tx.preview(s, data, acct["id"])
        assert not isinstance(caught.value, tx.UnknownCsv)
        with pytest.raises(ImportFormatError, match="not valid UTF-8"):
            tx.file_refs(data, s)


SIGNED = {
    "date": "Date",
    "description": ["Description"],
    "amount": {"signed": "Amount", "flip": False},
    "balance": "Balance",
}


def import_text(app, acct, text: bytes):
    csv = read_any_csv(text)
    with session_scope(app.state.engine) as s:
        save_format(s, "Northbank", csv, Mapping.for_header(SIGNED, csv.header), None)
        return tx.commit_detailed(s, text, acct["id"], "auto", None)


def test_a_blank_balance_on_a_days_last_row_leaves_that_day_out(client, app):
    acct = make_account(client, "Current", "current")
    done = import_text(
        app,
        acct,
        b"Date,Description,Amount,Balance\n"
        b"01/11/2026,Opening,100.00,100.00\n"
        b"02/11/2026,A,-5.00,95.00\n"
        b"02/11/2026,B,-20.00,\n"
        b"03/11/2026,C,-1.00,\n"
        b"04/11/2026,D,-1.00,74.00\n",
    )
    # 02/11 closes on B, which has no balance, and 03/11 on C: neither day is recorded, and
    # the 95.00 on A is not taken for 02/11's close. 04/11 is the newest day.
    assert done.added == 5 and done.balances_recorded == 1
    assert snapshots(app, acct["id"]) == [(date(2026, 11, 1), 10000, "statement")]


def test_several_rows_on_one_day_close_it_on_the_last_one_oldest_first(client, app):
    acct = make_account(client, "Current", "current")
    done = import_text(
        app,
        acct,
        b"Date,Description,Amount,Balance\n"
        b"01/11/2026,Opening,100.00,100.00\n"
        b"02/11/2026,A,-5.00,95.00\n"
        b"02/11/2026,B,-20.00,75.00\n"
        b"02/11/2026,C,-1.00,74.00\n"
        b"03/11/2026,D,-1.00,73.00\n",
    )
    assert done.balances_recorded == 2 and done.balance_note is None
    assert snapshots(app, acct["id"]) == [
        (date(2026, 11, 1), 10000, "statement"),
        (date(2026, 11, 2), 7400, "statement"),
    ]


def test_dates_out_of_order_record_no_balances(client, app):
    acct = make_account(client, "Current", "current")
    done = import_text(
        app,
        acct,
        b"Date,Description,Amount,Balance\n"
        b"01/11/2026,Opening,100.00,100.00\n"
        b"03/11/2026,A,-5.00,95.00\n"
        b"02/11/2026,B,-10.00,85.00\n"
        b"04/11/2026,C,-1.00,84.00\n",
    )
    assert done.added == 4 and done.balances_recorded == 0
    assert done.balance_note == (
        "Balances were not recorded: the dates in this file are out of order."
    )
    assert snapshots(app, acct["id"]) == []


def test_balances_recorded_counts_only_new_days(client, app):
    acct = make_account(client, "Current", "current")
    store(app, "harbour_split.csv", HARBOUR, "Harbour")
    assert run(app, acct["id"], "harbour_split.csv").balances_recorded == 5
    again = run(app, acct["id"], "harbour_split.csv")
    assert again.added == 0 and again.balances_recorded == 0 and again.balance_note is None
    # A later file overlapping the first on its last two days adds only its new days.
    text = (
        b"Date,Description,Paid in,Paid out,Balance\n"
        b"21/11/2026,Coffee Corner,,3.80,3208.60\n"
        b'28/11/2026,RENT HARBOUR LETTINGS,,"1,250.00",1958.60\n'
        b"29/11/2026,Shop,,8.60,1950.00\n"
        b"30/11/2026,Shop,,50.00,1900.00\n"
    )
    with session_scope(app.state.engine) as s:
        done = tx.commit_detailed(s, text, acct["id"], "auto", None)
    assert done.added == 2 and done.balances_recorded == 2
    assert len(snapshots(app, acct["id"])) == 7
