from datetime import date

import pytest
from pdf_helpers import revolut_pdf

from njord.documents.pdf_text import read_pages
from njord.imports.revolut_statement import is_revolut, parse_revolut
from njord.imports.snapshot_csv import ImportFormatError

D = date


def _gbp(
    rows,
    opening="0.00",
    closing="10.00",
    period="January 1, 2026 to June 18, 2026",
    currency="GBP",
    symbol="£",
):
    return {
        "currency": currency,
        "symbol": symbol,
        "opening": opening,
        "closing": closing,
        "period": period,
        "rows": rows,
    }


ROWS_1 = [
    (
        "Jan 29, 2026",
        "Open banking top-up",
        "",
        "300.00",
        "300.00",
        ["Reference: ABC123", "From: SOME NAME, 12345678"],
    ),
    ("Jan 30, 2026", "Exchanged to VND", "100.00", "", "200.00", ["15,000,000 VND"]),
    ("Mar 3, 2026", "Payment from JORDAN", "", "10.00", "210.00"),
    ("Jun 17, 2026", "To Someone", "200.00", "", "10.00"),
]


def _two_sections():
    return [
        _gbp(ROWS_1),
        _gbp(
            [
                ("Jun 23, 2026", "Payment from JORDAN", "", "650.00", "660.00"),
                ("Jul 4, 2026", "To Someone", "600.00", "", "60.00"),
            ],
            opening="10.00",
            closing="60.00",
            period="June 18, 2026 to November 30, 2026",
        ),
        _gbp(
            [("Nov 16, 2026", "Payment from ACME", "", "12,000.00", "12,000.00")],
            opening="0.00",
            closing="12,000.00",
            period="June 18, 2026 to November 30, 2026",
            currency="USD",
            symbol="$",
        ),
    ]


def _parse(sections):
    return parse_revolut(read_pages(revolut_pdf(sections)))


def test_it_recognises_a_revolut_statement_and_not_a_barclays_one():
    assert is_revolut(read_pages(revolut_pdf(_two_sections())))
    from pdf_helpers import statement_pdf

    assert not is_revolut(read_pages(statement_pdf([("06 Feb", "Start balance", "", "", "1.00")])))


def test_each_currency_is_one_statement_joining_its_sections():
    got = _parse(_two_sections())
    assert set(got) == {"Revolut GBP", "Revolut USD"}
    gbp, usd = got["Revolut GBP"], got["Revolut USD"]
    assert (gbp.currency, gbp.start_minor, gbp.end_minor) == ("GBP", 0, 6_000)
    assert (gbp.period_start, gbp.period_end) == (D(2026, 1, 1), D(2026, 11, 30))
    assert (usd.currency, usd.end_minor) == ("USD", 1_200_000)
    assert gbp.problems == [] and usd.problems == []


def test_money_out_is_negative_and_money_in_positive_and_foreign_amounts_are_not_rows():
    gbp = _parse(_two_sections())["Revolut GBP"]
    assert [(r.posted_on, r.amount_minor) for r in gbp.rows] == [
        (D(2026, 1, 29), 30_000),
        (D(2026, 1, 30), -10_000),
        (D(2026, 3, 3), 1_000),
        (D(2026, 6, 17), -20_000),
        (D(2026, 6, 23), 65_000),
        (D(2026, 7, 4), -60_000),
    ]
    assert (
        gbp.rows[0].description == "Open banking top-up Reference: ABC123 From: SOME NAME, 12345678"
    )
    assert "15,000,000" not in gbp.rows[1].description


def test_month_end_balances_come_from_the_running_balance():
    gbp = _parse(_two_sections())["Revolut GBP"]
    got = dict(gbp.balances)
    assert got[D(2026, 1, 31)] == 20_000  # after the 30 January row
    assert got[D(2026, 2, 28)] == 20_000  # nothing happened in February
    assert got[D(2026, 6, 30)] == 66_000  # after the 23 June row
    assert D(2026, 11, 30) not in got  # the end balance is stored separately


def test_a_running_balance_that_does_not_follow_is_reported():
    sections = _two_sections()
    sections[0]["rows"][1] = ("Jan 30, 2026", "Exchanged to VND", "100.00", "", "150.00")
    assert any("balance" in msg for _, msg in _parse(sections)["Revolut GBP"].problems)


def test_totals_that_do_not_match_the_rows_are_reported():
    sections = _two_sections()
    sections[0]["closing"] = "9.99"
    assert any("closing" in msg for _, msg in _parse(sections)["Revolut GBP"].problems)


def test_a_new_section_must_open_where_the_last_one_closed():
    sections = _two_sections()
    sections[1]["opening"] = "7.00"
    assert any("open" in msg for _, msg in _parse(sections)["Revolut GBP"].problems)


def test_a_pdf_without_transaction_sections_is_refused():
    with pytest.raises(ImportFormatError):
        parse_revolut([[]])


def _overdrawn():
    return [
        _gbp(
            [
                ("Jan 5, 2026", "To Shop", "5.00", "", "-5.00"),
                ("Feb 5, 2026", "Payment from JORDAN", "", "10.00", "5.00"),
            ],
            opening="0.00",
            closing="5.00",
            period="January 1, 2026 to February 28, 2026",
        )
    ]


def test_a_negative_running_balance_is_read_and_checked_like_any_other():
    statements = parse_revolut(read_pages(revolut_pdf(_overdrawn())))
    s = statements["Revolut GBP"]
    assert s.problems == []
    assert [r.amount_minor for r in s.rows] == [-500, 1_000]
    assert dict(s.balances)[D(2026, 1, 31)] == -500


def test_a_negative_opening_balance_in_the_totals_line_is_read():
    section = _gbp(
        [("Jan 5, 2026", "Payment from JORDAN", "", "20.00", "15.00")],
        opening="-5.00",
        closing="15.00",
        period="January 1, 2026 to January 31, 2026",
    )
    s = parse_revolut(read_pages(revolut_pdf([section])))["Revolut GBP"]
    assert s.problems == [] and s.start_minor == -500


def test_a_wrong_balance_is_still_caught_when_it_is_negative():
    section = _overdrawn()
    section[0]["rows"][0] = ("Jan 5, 2026", "To Shop", "5.00", "", "-6.00")
    s = parse_revolut(read_pages(revolut_pdf(section)))["Revolut GBP"]
    assert any("balance" in message for _, message in s.problems)
