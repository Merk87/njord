from datetime import date

import pytest
from pdf_helpers import make_pdf

from njord.documents.pdf_text import read_pages
from njord.imports.mortgage_pdf import parse_mortgage
from njord.imports.snapshot_csv import ImportFormatError


def _lines(*texts: str) -> bytes:
    return make_pdf([[(58, 780 - 14 * i, t) for i, t in enumerate(texts)]])


BARCLAYS = _lines(
    "Today: Mon Nov 30 09:51:41 GMT 2026",
    "Mortgage Summary",
    "Mortgage balance \xa3400,000.50",
    "Monthly payment \xa32,000.25",
    "Current interest rate 3.95%",
    "Interest charged Daily",
    "Recent activity",
    "16/11/2026 Instalment due \xa32,000.25",
    "09/11/2026 Direct Debit \xa32,000.25",
    "15/10/2026 Instalment due \xa32,000.25",
    "15/09/2026 Instalment due \xa32,000.25",
)

LLOYDS = _lines(
    "Lloyds Bank - View Product Details",
    "YOUR MORTGAGE 0000000000",
    "\xa3 250,000.10 as at 29 Nov 2026",
    "\xa31,500.00 Current monthly payment",
    "Next payment due on 8th",
    "INTEREST RATE AS AT 29 NOV 2026 4.50%",
    "DATE TRANSACTION OUT(\xa3) IN(\xa3) BALANCE(\xa3)",
    "09 Nov 26 Direct Debit 1500.00 250000.10",
    "31 Oct 26 Interest 900.10 251500.10",
    "08 Oct 26 Direct Debit 1550.00 250600.00",
    "30 Sep 26 Interest 1000.00 252150.00",
    "30 Sep 26 Interest Refund 100.00 253150.00",
)


def test_barclays_summary_fields():
    doc = parse_mortgage(read_pages(BARCLAYS))
    assert doc.lender == "barclays"
    assert (doc.as_of, doc.balance_minor) == (date(2026, 11, 30), 40_000_050)
    assert (doc.payment_minor, doc.rate_ppm, doc.basis) == (200_025, 39_500, "daily")
    assert doc.payment_day == 15  # the day instalments fall due, not the weekend-shifted one
    assert doc.balances == [(date(2026, 11, 30), 40_000_050)]


def test_lloyds_page_gives_the_balance_history_and_payment_changes():
    doc = parse_mortgage(read_pages(LLOYDS))
    assert doc.lender == "lloyds"
    assert (doc.as_of, doc.balance_minor) == (date(2026, 11, 29), 25_000_010)
    assert (doc.payment_minor, doc.rate_ppm, doc.payment_day) == (150_000, 45_000, 8)
    assert doc.basis is None  # the page does not say how interest is charged
    assert doc.balances == [
        (date(2026, 9, 30), 25_215_000),  # two rows that day: the first one listed is the last
        (date(2026, 10, 8), 25_060_000),
        (date(2026, 10, 31), 25_150_010),
        (date(2026, 11, 9), 25_000_010),
        (date(2026, 11, 29), 25_000_010),
    ]
    assert doc.payments == [(date(2026, 10, 8), 155_000), (date(2026, 11, 9), 150_000)]


@pytest.mark.parametrize("data", [_lines("Hello"), _lines("Mortgage Summary")])
def test_other_pdfs_are_refused(data):
    with pytest.raises(ImportFormatError):
        parse_mortgage(read_pages(data))


def test_a_lloyds_row_with_a_single_amount_is_refused_not_read_as_a_balance():
    page = _lines(
        "Lloyds Bank - View Product Details",
        "\xa3 250,000.10 as at 29 Nov 2026",
        "\xa31,500.00 Current monthly payment",
        "INTEREST RATE AS AT 29 NOV 2026 4.50%",
        "31 Oct 26 Interest 900.10",
    )
    with pytest.raises(ImportFormatError, match="could not be read"):
        parse_mortgage(read_pages(page))


def test_lloyds_balances_that_do_not_follow_the_amounts_are_refused():
    page = _lines(
        "Lloyds Bank - View Product Details",
        "\xa3 250,000.10 as at 29 Nov 2026",
        "\xa31,500.00 Current monthly payment",
        "INTEREST RATE AS AT 29 NOV 2026 4.50%",
        "09 Nov 26 Direct Debit 1500.00 250000.10",
        "31 Oct 26 Interest 900.10 999999.99",
        "08 Oct 26 Direct Debit 1500.00 250600.00",
    )
    with pytest.raises(ImportFormatError, match="follow"):
        parse_mortgage(read_pages(page))


def test_the_real_shaped_history_passes_the_balance_chain():
    parse_mortgage(read_pages(LLOYDS))  # rows chain: 250000.10 <- 251500.10 <- 250600.00 ...


def test_another_lloyds_group_page_is_not_taken_for_the_account_page():
    page = _lines(
        "Lloyds Banking Group", "Current monthly payment", "\xa31,500.00 Current monthly payment"
    )
    with pytest.raises(ImportFormatError):
        parse_mortgage(read_pages(page))


# --- independent review (2026-12-01) -------------------------------------------------------


def _doc():
    from njord.imports.mortgage_pdf import MortgageDoc

    return MortgageDoc(
        "barclays",
        date(2026, 10, 31),
        190_000_00,
        900_00,
        4_500_00 // 100,
        1,
        "daily",
        [(date(2026, 9, 30), 191_000_00), (date(2026, 10, 31), 190_000_00)],
        [],
    )


def test_a_balance_on_the_pdf_replaces_an_estimate_for_that_date_instead_of_conflicting(session):
    from sqlalchemy import select

    from njord.accounts.service import create_account, create_institution, create_member
    from njord.ledger.snapshots import add_snapshot
    from njord.models import BalanceSnapshot
    from njord.mortgage.pdf_import import apply_import, plan_import

    member = create_member(session, "Owner")
    inst = create_institution(session, "Lender")
    account = create_account(
        session,
        institution_id=inst.id,
        name="Mortgage",
        type="mortgage",
        currency="GBP",
        owners={member.id: 10000},
    )
    add_snapshot(session, account.id, date(2026, 9, 30), 191_100_00, "estimate")  # reconstructed
    add_snapshot(session, account.id, date(2026, 10, 31), 190_000_00, "estimate")  # same amount
    plan = plan_import(session, account.id, _doc())
    assert plan.conflicts == [] and len(plan.new_snapshots) == 2
    apply_import(session, account.id, plan)
    rows = session.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id == account.id))
    assert sorted((r.as_of, r.amount_minor, r.source) for r in rows) == [
        (date(2026, 9, 30), 191_000_00, "mortgage_pdf"),
        (date(2026, 10, 31), 190_000_00, "mortgage_pdf"),
    ]
