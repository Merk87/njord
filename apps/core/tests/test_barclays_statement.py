from datetime import date

import pytest
from pdf_helpers import make_pdf

from njord.documents.pdf_text import read_pages
from njord.imports.barclays_statement import parse_statement
from njord.imports.snapshot_csv import ImportFormatError

CHAR = 5.4  # Courier at 9pt


def _r(right: float, text: str):
    return right - len(text) * CHAR


def _row(y, day="", desc="", out="", in_="", bal=""):
    cells = []
    if day:
        cells.append((58, y, day))
    if desc:
        cells.append((100, y, desc))
    if out:
        cells.append((_r(305, out), y, out))
    if in_:
        cells.append((_r(359, in_), y, in_))
    if bal:
        cells.append((_r(412, bal), y, bal))
    return cells


def _page(rows, header=True, account="Sort code 11-22-33 • Account number 12345678"):
    cells = [(58, 780, account), (58, 760, "Date"), (100, 760, "Description")]
    cells += [(256, 760, "Money out"), (318, 760, "Money in"), (_r(412, "Balance"), 760, "Balance")]
    if not header:
        cells = cells[:1]
    y = 740
    for row in rows:
        cells += row(y) if callable(row) else row
        y -= 14
    return cells


def _statement(*pages):
    cover = [(58, 780, "Your statement"), (58, 760, "05 Feb 2026 - 05 Mar 2026")]
    return make_pdf([cover, *pages])


def _basic():
    rows = [
        _row(0, "06 Feb", "Start balance", bal="1,000.00"),
        _row(0, "07 Feb", "Direct Debit to Gym", out="25.00", bal="975.00"),
        _row(0, "", "Ref: ABC123"),
        _row(0, "09 Feb", "Received From Tenant", in_="400.00"),
        _row(0, "", "Direct Debit to Water", out="30.50", bal="1,344.50"),
        _row(0, "05 Mar", "End balance", bal="1,344.50"),
    ]
    return rows


def _fix_y(rows):
    return [lambda y, r=r: [(x, y, t) for x, _, t in r] for r in rows]


def test_reads_account_period_balances_and_signed_rows():
    st = parse_statement(read_pages(_statement(_page(_fix_y(_basic())))))
    assert st.account == "11-22-33 12345678"
    assert (st.period_start, st.period_end) == (date(2026, 2, 5), date(2026, 3, 5))
    assert (st.start_minor, st.end_minor) == (100_000, 134_450)
    assert st.problems == []
    assert [(r.posted_on, r.amount_minor) for r in st.rows] == [
        (date(2026, 2, 7), -2500),
        (date(2026, 2, 9), 40_000),
        (date(2026, 2, 9), -3050),  # a row with no date belongs to the previous date
    ]
    assert st.rows[0].description == "Direct Debit to Gym Ref: ABC123"


def test_the_year_follows_the_period_across_new_year():
    cover = [(58, 780, "Statement"), (58, 760, "23 Dec 2025 - 22 Jan 2026")]
    rows = [
        _row(0, "23 Dec", "Start balance", bal="10.00"),
        _row(0, "31 Dec", "Fee", out="1.00", bal="9.00"),
        _row(0, "05 Jan", "Refund", in_="1.00", bal="10.00"),
        _row(0, "22 Jan", "End balance", bal="10.00"),
    ]
    st = parse_statement(read_pages(make_pdf([cover, _page(_fix_y(rows))])))
    assert [r.posted_on for r in st.rows] == [date(2025, 12, 31), date(2026, 1, 5)]


def test_a_row_that_continues_on_the_next_page_is_kept_once():
    p1 = _page(
        _fix_y(
            [
                _row(0, "06 Feb", "Start balance", bal="100.00"),
                _row(0, "07 Feb", "A", out="1.00", bal="99.00"),
            ]
        )
    )
    p2 = _page(
        _fix_y(
            [
                _row(0, "08 Feb", "B", out="2.00", bal="97.00"),
                _row(0, "05 Mar", "End balance", bal="97.00"),
            ]
        )
    )
    st = parse_statement(read_pages(_statement(p1, p2)))
    assert [r.amount_minor for r in st.rows] == [-100, -200]
    assert st.problems == []


def test_a_balance_that_does_not_follow_is_reported():
    rows = _basic()
    rows[1] = _row(
        0, "07 Feb", "Direct Debit to Gym", out="25.00", bal="900.00"
    )  # wrong running balance
    st = parse_statement(read_pages(_statement(_page(_fix_y(rows)))))
    assert any("balance" in msg for _, msg in st.problems)


def test_end_balance_that_does_not_match_the_rows_is_reported():
    rows = _basic()
    rows[-1] = _row(0, "05 Mar", "End balance", bal="9,999.00")
    st = parse_statement(read_pages(_statement(_page(_fix_y(rows)))))
    assert any("end balance" in msg for _, msg in st.problems)


def test_a_page_that_is_not_a_statement_is_refused():
    with pytest.raises(ImportFormatError, match="statement"):
        parse_statement(read_pages(make_pdf([[(58, 700, "Hello")]])))


@pytest.mark.parametrize(
    ("text", "start", "end"),
    [
        ("23 Jan - 20 Feb 2026", date(2026, 1, 23), date(2026, 2, 20)),
        ("23 Dec - 22 Jan 2026", date(2025, 12, 23), date(2026, 1, 22)),
    ],
)
def test_a_period_with_the_year_only_at_the_end(text, start, end):
    cover = [(58, 780, "Statement"), (58, 760, text)]
    rows = [
        _row(0, start.strftime("%d %b"), "Start balance", bal="10.00"),
        _row(0, end.strftime("%d %b"), "End balance", bal="10.00"),
    ]
    st = parse_statement(read_pages(make_pdf([cover, _page(_fix_y(rows))])))
    assert (st.period_start, st.period_end) == (start, end)


def test_the_account_comes_from_the_table_page_not_the_cover():
    cover = [
        (58, 780, "05 Feb 2026 - 05 Mar 2026"),
        (
            58,
            760,
            "Sort code 99-99-99 • Account no 99999999",
        ),  # another account, listed on the cover
    ]
    rows = [
        _row(0, "06 Feb", "Start balance", bal="10.00"),
        _row(0, "05 Mar", "End balance", bal="10.00"),
    ]
    page = _page(_fix_y(rows), account="")
    page += [(58, 795, "• Sort Code 11-22-33"), (58, 790, "• Account no. 12345678")]
    st = parse_statement(read_pages(make_pdf([cover, page])))
    assert st.account == "11-22-33 12345678"


def test_a_slow_looking_page_with_thousands_of_lines_is_read_quickly():
    import time

    from njord.documents.pdf_text import read_pages

    cells = [(10, 780 - (i % 760) * 1.0, "x") for i in range(3000)]
    start = time.perf_counter()
    read_pages(make_pdf([cells]))
    assert time.perf_counter() - start < 3


@pytest.mark.parametrize(
    ("statement_date", "first_row", "start", "end"),
    [
        ("Statement date 30 Jan 2026", "01 Jan", date(2026, 1, 1), date(2026, 1, 30)),
        ("Statement date 22 Jan 2026", "23 Dec", date(2025, 12, 23), date(2026, 1, 22)),
    ],
)
def test_the_period_comes_from_the_statement_date_when_its_range_is_not_printed(
    statement_date, first_row, start, end
):
    cover = [(58, 780, "Your statement"), (58, 760, statement_date)]
    rows = [
        _row(0, first_row, "Start balance", bal="10.00"),
        _row(0, end.strftime("%d %b"), "End balance", bal="10.00"),
    ]
    st = parse_statement(read_pages(make_pdf([cover, _page(_fix_y(rows))])))
    assert (st.period_start, st.period_end) == (start, end)
