"""Which account an unnamed file carries on from. Synthetic data only."""

from datetime import date, timedelta
from itertools import count
from pathlib import Path

import pytest
from pdf_helpers import revolut_pdf

from njord.accounts.service import create_account, create_member, delete_account
from njord.documents.pdf_text import read_pages
from njord.imports import whose
from njord.imports.any_csv import read_any_csv
from njord.imports.formats import Mapping, save_format
from njord.imports.revolut_statement import parse_revolut
from njord.imports.snapshot_csv import ImportFormatError
from njord.models import BalanceSnapshot, BankTransaction, ImportBatch, Institution

D = date
NOV_30, DEC_1, DEC_31 = D(2026, 11, 30), D(2026, 12, 1), D(2026, 12, 31)
PARSER = "tx_revolut_pdf/1"
HARBOUR_CSV = (
    Path(__file__).parent / "fixtures" / "synthetic" / "csv" / "harbour_split.csv"
).read_bytes()
HARBOUR = {
    "date": "Date",
    "description": ["Description"],
    "amount": {"money_in": "Paid in", "money_out": "Paid out"},
    "balance": "Balance",
}
_serial = count(1)


def account(
    s,
    name="Alex",
    *,
    bank="Revolut",
    type="current",
    currency="GBP",
    ref=None,
    received: str | None = PARSER,
    status="active",
):
    """An account; with `received`, one that has had a file of that parser."""
    inst = s.query(Institution).filter_by(name=bank).one_or_none()
    if inst is None:
        inst = Institution(name=bank)  # not stripped, unlike `create_institution`
        s.add(inst)
        s.flush()
    member = create_member(s, f"Member {next(_serial)}")
    made = create_account(
        s,
        institution_id=inst.id,
        name=name,
        type=type,
        currency=currency,
        member_ids=[member.id],
    )
    made.source_ref, made.status = ref, status
    if received:
        batch(s, made, received)
    s.flush()
    return made


def batch(s, acct, parser=PARSER, status="committed"):
    made = ImportBatch(
        file_sha256=f"digest-{next(_serial)}", parser=parser, status=status, account_id=acct.id
    )
    s.add(made)
    s.flush()
    return made


def balance(s, acct, on, amount, source="statement"):
    s.add(
        BalanceSnapshot(
            account_id=acct.id,
            as_of=on,
            amount_minor=amount,
            currency=acct.currency,
            source=source,
        )
    )
    s.flush()


def payment(s, acct, on, amount, excluded=False):
    held = batch(s, acct, "test/1")
    s.add(
        BankTransaction(
            account_id=acct.id,
            posted_on=on,
            amount_minor=amount,
            currency=acct.currency,
            description="Synthetic",
            row_key=f"key-{next(_serial)}",
            import_batch_id=held.id,
            excluded=excluded,
        )
    )
    s.flush()


def facts(begins=DEC_1, ends=DEC_31, opening=9_000, payments=(), owed=False):
    return whose.FileFacts(begins, ends, tuple(payments), opening, owed)


def among(s, *at_bank):
    return whose.possible(s, "revolut_pdf", "GBP", "Revolut GBP", list(at_bank))


def carried(s, file, *at_bank):
    return whose.carries_on(s, file, among(s, *at_bank))


def alex_and_sam(s, alex_has, sam_has, sam_received=PARSER):
    alex = account(s, "Alex")
    sam = account(s, "Sam", received=sam_received)
    balance(s, alex, NOV_30, alex_has)
    balance(s, sam, NOV_30, sam_has)
    return alex, sam


# 1
def test_only_a_long_enough_reference_names_an_account():
    for ref in ("20-00-00 12345678", "99-88-77 33334471"):
        assert whose.names_account(ref)
    too_long = "x" * 33 + "12345678"
    assert len(too_long) == 41
    for ref in ("Revolut GBP", "Current 2026", "\u2022\u20224471", "", None, too_long):
        assert not whose.names_account(ref)


# 2
def test_the_account_whose_balance_the_file_opens_at_is_the_answer(session):
    alex, sam = alex_and_sam(session, 25_000, 9_000)
    assert carried(session, facts(), alex, sam) == sam


# 3
def test_two_matches_or_a_zero_opening_give_no_answer(session):
    alex, sam = alex_and_sam(session, 9_000, 9_000)
    assert carried(session, facts(), alex, sam) is None


def test_a_zero_opening_proves_nothing(session):
    alex, sam = alex_and_sam(session, 25_000, 0)
    assert carried(session, facts(opening=0), alex, sam) is None


# 4
def test_a_match_that_never_received_this_kind_of_file_is_not_chosen(session):
    alex, sam = alex_and_sam(session, 25_000, 9_000, sam_received=None)
    assert sam in among(session, alex, sam).accounts
    assert carried(session, facts(), alex, sam) is None


# 5
def test_payments_since_the_last_balance_are_added(session):
    sam = account(session, "Sam")
    balance(session, sam, D(2026, 11, 4), 229_620)
    payment(session, sam, D(2026, 11, 9), -820)
    assert carried(session, facts(opening=228_800)) == sam


# 6
def test_a_card_counts_what_is_owed(session):
    card = account(session, "Card", type="credit_card")
    balance(session, card, D(2026, 11, 29), 9_500)
    payment(session, card, NOV_30, -500)
    assert carried(session, facts(opening=10_000, owed=True)) == card
    assert carried(session, facts(opening=10_000, owed=False)) is None


# 7
@pytest.mark.parametrize("source", ["estimate", "market"])
def test_a_reconstructed_balance_proves_nothing(session, source):
    alex = account(session)
    balance(session, alex, NOV_30, 9_000, source)
    assert carried(session, facts()) is None


# 8
def test_every_stored_payment_in_the_period_must_be_in_the_file(session):
    alex = account(session)
    balance(session, alex, D(2026, 10, 31), 10_000)
    payment(session, alex, D(2026, 11, 5), -500)
    payment(session, alex, D(2026, 11, 20), 700, excluded=True)

    def november(*payments):
        return facts(D(2026, 11, 1), NOV_30, 10_000, payments)

    others = [(D(2026, 11, 2), -100), (D(2026, 11, 5), -500)]
    full = november(*others, (D(2026, 11, 5), -250), (D(2026, 11, 20), 700))
    assert carried(session, full) == alex
    changed = november((D(2026, 11, 5), -900), (D(2026, 11, 20), 700))
    assert carried(session, changed) is None
    assert carried(session, november((D(2026, 11, 5), -500))) is None  # the excluded one
    payment(session, alex, D(2026, 11, 5), -500)  # stored twice, in the file once
    assert carried(session, full) is None


# 9
def test_a_payment_far_from_the_file_does_not_matter(session):
    alex = account(session)
    balance(session, alex, D(2026, 1, 31), 9_000)
    payment(session, alex, D(2026, 7, 10), -300)
    assert carried(session, facts(D(2026, 2, 1), D(2026, 2, 28))) == alex


# 10
def test_payments_after_the_file_do_not_matter(session):
    alex = account(session)
    balance(session, alex, D(2026, 9, 30), 9_000)
    payment(session, alex, D(2026, 11, 3), -400)
    october = (D(2026, 10, 1), D(2026, 10, 31))
    assert carried(session, facts(*october)) == alex
    assert carried(session, facts(*october, payments=[(D(2026, 10, 9), -100)])) == alex


# 11
def test_the_last_balance_counts_for_45_days(session):
    alex = account(session)
    balance(session, alex, NOV_30, 9_000)
    last = NOV_30 + timedelta(days=45)
    assert last == D(2027, 1, 14)
    assert carried(session, facts(last, last)) == alex
    day_after = last + timedelta(days=1)
    assert carried(session, facts(day_after, day_after)) is None


def test_a_payment_does_not_make_an_old_balance_recent(session):
    alex = account(session)
    balance(session, alex, D(2026, 9, 30), 10_000)
    payment(session, alex, D(2026, 11, 25), 1_000)
    assert carried(session, facts(opening=11_000)) is None


# 12
def test_possible_accounts_for_a_saved_format(session):
    def acct(name, bank="Harbour", received=None, **kw):
        return account(session, name, bank=bank, received=received, **kw)

    had_one = acct("Had one", "Elsewhere", "tx_format:3/1")
    at_bank = acct("At the bank", " harbour ")
    acct("Harbourside", "Harbourside")
    acct("Mortgage", type="mortgage")
    acct("House", type="property")
    acct("Closed", received="tx_format:3/1", status="closed")
    acct("Euros", received="tx_format:3/1", currency="EUR")
    undone = acct("Undone", "Elsewhere")
    batch(session, undone, "tx_format:3/1", status="undone")
    acct("Other format", "Elsewhere", "tx_format:4/1")
    acct("Shares a reference", "Elsewhere", ref="Current")

    found = whose.possible(
        session, "format:3", "GBP", "Current", whose.at_format_bank(session, "Harbour")
    )
    assert found.accounts == [had_one, at_bank]
    assert found.received == {had_one.id}


# 13
def test_an_account_holding_another_reference_is_left_out(session):
    everyday = account(session, "Everyday", ref="Everyday")
    assert whose.possible(session, "revolut_pdf", "GBP", "Current", [everyday]).accounts == []
    label = "Synthetic current account label " + "x" * 28
    assert len(label) == 60
    cut = account(session, "Cut", ref=label[:40])
    assert whose.possible(session, "revolut_pdf", "GBP", label, [cut]).accounts == [cut]


# 14
def test_a_new_account_never_takes_a_deleted_ones_id_or_history(session):
    old = account(session, "Old")
    old_id = old.id
    delete_account(session, old_id)
    new = account(session, "New", received=None)
    assert new.id > old_id
    # Still so when the replacement goes too, and an account with a lower id is deleted after it.
    lower = account(session, "Lower", received=None)
    newest = account(session, "Newest", received=None)
    newest_id = newest.id
    delete_account(session, newest_id)
    delete_account(session, lower.id)
    last = account(session, "Last", received=None)
    assert last.id > newest_id
    found = among(session, new, last)
    assert found.accounts == [new, last] and not found.received


def saved(session, mapping, bank="Harbour", data=HARBOUR_CSV) -> str:
    made = save_format(session, bank, read_any_csv(data), Mapping.model_validate(mapping), None)
    return f"format:{made.id}"


def lines(*rows: str) -> bytes:
    return ("\n".join(["Date,Description,Paid in,Paid out,Balance", *rows]) + "\n").encode()


# 15
def test_a_saved_formats_csv_gives_its_period_payments_and_opening(session):
    profile = saved(session, HARBOUR)
    rows = HARBOUR_CSV.decode().strip().splitlines()[1:]

    def read(data, how=profile):
        return whose.file_facts(session, data, how, "GBP", None)

    got = read(HARBOUR_CSV)
    assert (got.begins_on, got.ends_on) == (D(2026, 11, 1), D(2026, 11, 28))
    assert [a for _, a in got.payments] == [250_000, -4_560, 20_000, -14_200, -380, -125_000]
    assert got.opening_minor == 70_000 and got.owed is False

    reversed_ = read(lines(*reversed(rows)))
    assert reversed_.payments == got.payments[::-1]
    assert (reversed_.begins_on, reversed_.ends_on) == (got.begins_on, got.ends_on)
    assert reversed_.opening_minor == 70_000

    unmapped = {k: v for k, v in HARBOUR.items() if k != "balance"}
    assert read(HARBOUR_CSV, saved(session, unmapped, "Unmapped")).opening_minor is None
    for broken in (
        [*rows[:2], rows[2].replace("200.00", "abc"), *rows[3:]],  # an unreadable row
        [rows[0].replace("3200.00", ""), *rows[1:]],  # the first row's balance blank
        ["01/11/2026" + row[10:] for row in rows],  # one day only
        [rows[0].replace("3200.00", "3201.00"), *rows[1:]],  # does not add up
        [rows[0], "30/11/2026" + rows[1][10:], *rows[2:]],  # dates out of order
    ):
        assert read(lines(*broken)).opening_minor is None


def test_a_balance_read_as_owed_adds_the_first_amount_back(session):
    card = lines(
        "01/11/2026,Synthetic shop,,20.00,120.00",
        "02/11/2026,Synthetic cafe,,5.00,125.00",
    )
    profile = saved(session, {**HARBOUR, "balance_owed": True}, "Card", card)
    got = whose.file_facts(session, card, profile, "GBP", None)
    assert got.opening_minor == 10_000 and got.owed is True


def test_only_the_wanted_accounts_rows_count(session):
    data = (
        b"Date,Account,Description,Amount,Balance\n"
        b"01/11/2026,Joint,Synthetic,-1.00,99.00\n"
        b"02/11/2026,Bills,Synthetic,-2.00,48.00\n"
        b"03/11/2026,Joint,Synthetic,-3.00,96.00\n"
    )
    mapping = {
        "date": "Date",
        "description": ["Description"],
        "amount": {"signed": "Amount"},
        "balance": "Balance",
        "account": "Account",
    }
    got = whose.file_facts(session, data, saved(session, mapping, data=data), "GBP", "Joint")
    assert got.payments == ((D(2026, 11, 1), -100), (D(2026, 11, 3), -300))
    assert got.opening_minor == 10_000


def test_a_built_in_csv_has_no_opening_and_skips_unreadable_rows(session):
    data = (
        b"Number,Date,Account,Amount,Subcategory,Memo\n"
        b",03/11/2026,Current,-1.00,PAYMENT,Synthetic\n"
        b",04/11/2026,Savings,-2.00,PAYMENT,Synthetic\n"
        b",05/11/2026,Current,oops,PAYMENT,Synthetic\n"
        b",06/11/2026,Current,4.00,PAYMENT,Synthetic\n"
    )
    got = whose.file_facts(session, data, "barclays", "GBP", "Current")
    assert got == whose.FileFacts(
        D(2026, 11, 3), D(2026, 11, 6), ((D(2026, 11, 3), -100), (D(2026, 11, 6), 400))
    )


# 16
@pytest.mark.parametrize(
    ("rows", "closing", "payments"),
    [
        ([("Nov 9, 2026", "To Someone", "8.20", "", "81.80")], "81.80", ((D(2026, 11, 9), -820),)),
        ([], "90.00", ()),
    ],
)
def test_a_revolut_statement_gives_its_printed_period_and_opening(session, rows, closing, payments):
    data = revolut_pdf(
        [
            {
                "currency": "GBP",
                "symbol": "\u00a3",
                "opening": "90.00",
                "closing": closing,
                "period": "November 1, 2026 to November 30, 2026",
                "rows": rows,
            }
        ]
    )
    got = whose.file_facts(session, data, "revolut_pdf", "GBP", "Revolut GBP")
    assert got == whose.FileFacts(D(2026, 11, 1), NOV_30, payments, 9_000)


@pytest.mark.parametrize(
    ("currency", "file_account"),
    [("GBP", "Revolut GBP"), ("GBP", None), ("GBP", "Revolut USD"), ("USD", "Revolut GBP")],
)
def test_another_accounts_statement_is_refused(session, currency, file_account):
    sections = [
        {
            "currency": code,
            "symbol": symbol,
            "opening": opening,
            "closing": opening,
            "period": "November 1, 2026 to November 30, 2026",
            "rows": [],
        }
        for code, symbol, opening in (("GBP", "\u00a3", "90.00"), ("USD", "$", "250.00"))
    ]
    data = revolut_pdf(sections)
    found = parse_revolut(read_pages(data))
    pounds, dollars = found["Revolut GBP"], found["Revolut USD"]

    def read(statement):
        return whose.file_facts(session, data, "revolut_pdf", currency, file_account, statement)

    matching = currency == "GBP" and file_account != "Revolut USD"
    if matching:
        assert read(pounds).opening_minor == 9_000
    else:
        with pytest.raises(ImportFormatError):
            read(pounds)
    with pytest.raises(ImportFormatError):
        read(dollars)


# 17
def test_the_likely_account_is_the_only_one_that_is_behind(session):
    alex, sam = account(session, "Alex"), account(session, "Sam")
    payment(session, alex, D(2026, 11, 20), -100)
    november = facts(D(2026, 11, 1), NOV_30, None)
    assert whose.likely(session, november, among(session, alex, sam)) == sam.id
    later = facts(D(2026, 11, 20), NOV_30, None)
    assert whose.likely(session, later, among(session, alex, sam)) is None
