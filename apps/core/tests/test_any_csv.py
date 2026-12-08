"""Reading any bank's CSV: header, delimiter, encoding, dates and amounts."""

import time
from datetime import date
from pathlib import Path

import pytest

from njord.imports.any_csv import (
    AnyCsv,
    header_key,
    parse_any_amount,
    parse_any_date,
    read_any_csv,
)
from njord.imports.snapshot_csv import ImportFormatError
from njord.imports.transactions import MAX_BYTES, MAX_ROWS
from njord.money import AmountError

FIXTURES = Path(__file__).parent / "fixtures" / "synthetic" / "csv"


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def test_reads_comma_semicolon_and_tab_files():
    harbour = read_any_csv(fixture("harbour_split.csv"))
    assert isinstance(harbour, AnyCsv)
    assert harbour.delimiter == ","
    assert harbour.encoding == "utf-8"
    assert harbour.header == ["Date", "Description", "Paid in", "Paid out", "Balance"]
    assert harbour.keys == ["date", "description", "paid in", "paid out", "balance"]
    assert len(harbour.rows) == 6
    assert harbour.rows[0] == (2, ["01/11/2026", "SALARY NORTHWIND LTD", "2,500.00", "", "3200.00"])

    northbank = read_any_csv(fixture("northbank_preamble.csv"))
    assert northbank.delimiter == ";"

    tabbed = read_any_csv(b"Date\tDescription\tAmount\n01/11/2026\tCoffee\t-3.80\n")
    assert tabbed.delimiter == "\t"
    assert tabbed.rows == [(2, ["01/11/2026", "Coffee", "-3.80"])]


def test_skips_preamble_lines_before_the_header():
    northbank = read_any_csv(fixture("northbank_preamble.csv"))
    assert northbank.keys == ["date", "description", "amount (£)", "balance (£)"]
    assert [line for line, _ in northbank.rows] == [4, 5, 6, 7]
    assert northbank.rows[0][1] == ["01/11/2026", "Salary Alex", "2.500,00", "3.500,00"]


def test_falls_back_to_windows_1252():
    northbank = read_any_csv(fixture("northbank_preamble.csv"))
    assert northbank.encoding == "windows-1252"
    assert "£" in northbank.header[2]
    # A UTF-8 byte order mark is not part of the first header cell.
    bom = read_any_csv(b"\xef\xbb\xbfDate,Description,Amount\n")
    assert bom.encoding == "utf-8"
    assert bom.header[0] == "Date"


def test_header_key_ignores_case_and_spaces():
    a = read_any_csv(b"Date,Description,Amount\n")
    b = read_any_csv(b" DATE ; description ;AMOUNT \n".replace(b";", b","))
    c = read_any_csv(b"Date;Description;Amount\n")
    assert header_key(a.keys) == header_key(b.keys) == header_key(c.keys)
    assert len(header_key(a.keys)) == 64
    assert header_key(a.keys) != header_key(["date", "description", "paid in"])
    assert header_key([" Date ", "AMOUNT"]) == header_key(["date", "amount"])


@pytest.mark.parametrize(
    "text",
    [
        "01/11/2026",
        "1-11-26",
        "01.11.2026",
        "2026-11-01 14:32",
        "2026-11-01T14:32:05",
        "1 Nov 2026",
        "1 November 2026",
        " 01/11/2026 ",
    ],
)
def test_dates_in_every_accepted_form(text):
    assert parse_any_date(text, "dmy") == date(2026, 11, 1)


def test_month_first_and_year_first_orders():
    assert parse_any_date("11/01/2026", "mdy") == date(2026, 11, 1)
    assert parse_any_date("2026/11/01", "ymd") == date(2026, 11, 1)
    # A four-digit year in front is unambiguous, whatever the order says.
    assert parse_any_date("2026-11-01 14:32", "mdy") == date(2026, 11, 1)
    assert parse_any_date("1 Nov 2026", "mdy") == date(2026, 11, 1)


@pytest.mark.parametrize(
    "text", ["", "   ", "soon", "31/02/2026", "13/13/2026", "1/1/1", "01/11/1850"]
)
def test_unreadable_dates_are_none(text):
    assert parse_any_date(text, "dmy") is None


def test_unknown_date_order_is_refused():
    with pytest.raises(ValueError):
        parse_any_date("01/11/2026", "ydm")


@pytest.mark.parametrize(
    ("text", "minor"),
    [
        ("1,234.56", 123456),
        ("-12.30", -1230),
        ("(12.30)", -1230),
        ("12.30-", -1230),
        ("£ 5.00", 500),
        ("-£5.00", -500),
        ("(£12.30)", -1230),
        ("+7.5", 750),
        ("0", 0),
    ],
)
def test_amount_forms(text, minor):
    assert parse_any_amount(text, "GBP", ".") == minor


def test_decimal_comma_only_when_asked():
    assert parse_any_amount("1.234,56", "GBP", ",") == 123456
    assert parse_any_amount("-12,30", "GBP", ",") == -1230
    assert parse_any_amount("(12,30)", "GBP", ",") == -1230
    assert parse_any_amount("£2.500,00", "GBP", ",") == 250000
    assert parse_any_amount("2500", "GBP", ",") == 250000
    with pytest.raises(AmountError):
        parse_any_amount("1.234,56", "GBP", ".")


@pytest.mark.parametrize("text", ["12.30", "1,234.56", "1.2345,00"])
def test_decimal_comma_never_guesses_a_point(text):
    with pytest.raises(AmountError):
        parse_any_amount(text, "GBP", ",")


@pytest.mark.parametrize("text", ["", "abc", "1.2.3", "12.345", "--5"])
def test_unreadable_amounts_are_refused(text):
    with pytest.raises(AmountError):
        parse_any_amount(text, "GBP", ".")


def test_unknown_decimal_mark_is_refused():
    with pytest.raises(ValueError):
        parse_any_amount("1.00", "GBP", ";")


def test_limits():
    with pytest.raises(ImportFormatError, match="too large"):
        read_any_csv(b"Date,Description,Amount\n" + b"x" * MAX_BYTES)
    rows = b"01/11/2026,Coffee,-3.80\n" * (MAX_ROWS + 1)
    data = b"Date,Description,Amount\n" + rows
    assert len(data) < MAX_BYTES
    with pytest.raises(ImportFormatError, match="too many rows"):
        read_any_csv(data)
    ok = read_any_csv(b"Date,Description,Amount\n" + b"01/11/2026,Coffee,-3.80\n" * MAX_ROWS)
    assert len(ok.rows) == MAX_ROWS


def test_header_only_file_has_no_rows():
    result = read_any_csv(fixture("header_only.csv"))
    assert result.keys == ["date", "description", "amount"]
    assert result.rows == []


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\n\n",
        b"just one line\n",
        b"a,b\n1,2\n",
        b"Date,Description,Amount\x00\n",
        b"\xff\xfe\x00",
    ],
)
def test_files_that_are_not_a_csv_are_refused(data):
    with pytest.raises(ImportFormatError):
        read_any_csv(data)


def test_blank_rows_are_skipped_and_lines_kept():
    result = read_any_csv(
        b"Date,Description,Amount\n\n01/11/2026,Coffee,-3.80\n, , \n02/11/2026,Tea,-2.00\n"
    )
    assert [line for line, _ in result.rows] == [3, 5]


def test_quoted_cells_keep_their_delimiter():
    result = read_any_csv(b'Date,Description,Amount\n01/11/2026,"Coffee, large",-3.80\n')
    assert result.rows[0][1] == ["01/11/2026", "Coffee, large", "-3.80"]


def test_other_fixtures_read():
    for name in ("kite_signed.csv", "kite_card.csv", "bare.csv"):
        result = read_any_csv(fixture(name))
        assert result.delimiter == "," and result.rows
    assert read_any_csv(fixture("kite_signed.csv")).keys[0] == "completed date"


def test_hostile_date_cells_are_read_quickly():
    for text in (
        "1/1/2026 14:32" + " " * 20_000 + "x",
        "1/1/2026 14:32" + " " * 20_000 + "10:00 x",
        "1 Nov 2026 14:32" + " " * 20_000 + "x",
        "1/1/2026" + " " * 20_000 + "x",
    ):
        started = time.perf_counter()
        assert parse_any_date(text, "dmy") is None
        assert time.perf_counter() - started < 0.5


def test_a_header_with_too_many_columns_is_refused():
    from njord.imports.any_csv import MAX_COLUMNS

    ok = ",".join(f"C{i}" for i in range(MAX_COLUMNS)) + "\n"
    assert len(read_any_csv(ok.encode()).header) == MAX_COLUMNS
    wide = ",".join(f"C{i}" for i in range(MAX_COLUMNS + 1)) + "\n"
    with pytest.raises(ImportFormatError, match="more columns than Njord reads"):
        read_any_csv(wide.encode())
