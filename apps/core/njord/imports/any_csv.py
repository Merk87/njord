"""Read any bank's transaction CSV: header, delimiter, encoding, dates and amounts.

This module only reads text. It says nothing about which column means what; that is a mapping
(stored or guessed) applied on top. Everything from the file stays text and is never evaluated.
Amounts become integer minor units through `njord.money.parse_amount`, never a float.
"""

import csv
import hashlib
import io
import re
from dataclasses import dataclass
from datetime import date

from njord.imports.snapshot_csv import ImportFormatError
from njord.imports.transactions import MAX_BYTES, MAX_ROWS
from njord.money import AmountError, parse_amount

DELIMITERS = (",", ";", "\t")
HEADER_SEARCH_LINES = 10  # the header is among the first ten non-blank lines
HEADER_MIN_CELLS = 3
MAX_COLUMNS = 200  # a bank statement has a dozen columns; more is not one


@dataclass(frozen=True)
class AnyCsv:
    header: list[str]  # the header cells as written, trimmed
    keys: list[str]  # the same, lower-cased
    rows: list[tuple[int, list[str]]]  # (line in the file, cells); blank rows are left out
    delimiter: str
    encoding: str


def _decode(data: bytes) -> tuple[str, str]:
    try:
        return data.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1252"), "windows-1252"
    except UnicodeDecodeError:
        raise ImportFormatError("the file is not readable text") from None


def _cells(line: str, delimiter: str) -> list[str]:
    try:
        return next(csv.reader([line], delimiter=delimiter), [])
    except csv.Error:
        return []


def _find_header(lines: list[str]) -> tuple[int, str] | None:
    """The index and delimiter of the first of the first ten non-blank lines with three cells."""
    seen = 0
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        seen += 1
        if seen > HEADER_SEARCH_LINES:
            return None
        best, best_count = None, 0
        for delimiter in DELIMITERS:
            count = len(_cells(line, delimiter))
            if count > best_count:
                best, best_count = delimiter, count
        filled = len([c for c in _cells(line, best) if c.strip()]) if best else 0
        if best and filled >= HEADER_MIN_CELLS:
            return index, best
    return None


def _check_header(header: list[str]) -> None:
    """Refuse a first row that is really data, and names that repeat. Never quotes a cell."""
    names = [cell for cell in header if cell]
    for cell in names:
        if any(parse_any_date(cell, order) is not None for order in DATE_ORDERS) or any(
            _is_amount(cell, decimal) for decimal in (".", ",")
        ):
            raise ImportFormatError(
                "this file has no row of column names: Njord needs the names in the first row"
            )
    seen: set[str] = set()
    for cell in names:
        if cell.lower() in seen:
            raise ImportFormatError(f"two columns share the name {cell[:60]!r}")
        seen.add(cell.lower())


def _is_amount(text: str, decimal: str) -> bool:
    try:
        parse_any_amount(text, "GBP", decimal)
        return True
    except AmountError:
        return False


def read_any_csv(data: bytes) -> AnyCsv:
    """Decode and split a CSV of any common shape; raise `ImportFormatError` when it is not one."""
    if len(data) > MAX_BYTES:
        raise ImportFormatError("file is too large")
    if b"\x00" in data:
        raise ImportFormatError("the file is not a CSV")
    text, encoding = _decode(data)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    found = _find_header(lines)
    if found is None:
        raise ImportFormatError("the file is not a CSV: no header row found")
    start, delimiter = found
    reader = csv.reader(io.StringIO("\n".join(lines[start:])), delimiter=delimiter)
    header: list[str] | None = None
    rows: list[tuple[int, list[str]]] = []
    try:
        while True:
            first_line = start + reader.line_num + 1
            record = next(reader, None)
            if record is None:
                break
            if header is None:
                header = [cell.strip() for cell in record]
                if len(header) > MAX_COLUMNS:
                    raise ImportFormatError(
                        f"this file has more columns than Njord reads ({MAX_COLUMNS})"
                    )
                _check_header(header)
                continue
            if all(not cell.strip() for cell in record):
                continue  # blank and delimiter-only rows
            rows.append((first_line, record))
            if len(rows) > MAX_ROWS:
                raise ImportFormatError(f"too many rows (maximum {MAX_ROWS})")
    except csv.Error:
        raise ImportFormatError("the file is not a readable CSV") from None
    if header is None:  # unreachable: the header line was found above
        raise ImportFormatError("the file is not a CSV: no header row found")
    return AnyCsv(
        header=header,
        keys=[cell.lower() for cell in header],
        rows=rows,
        delimiter=delimiter,
        encoding=encoding,
    )


def header_key(keys: list[str]) -> str:
    """A fingerprint of a header: the same for any case, surrounding spaces or delimiter."""
    normal = [key.strip().lower() for key in keys]
    return hashlib.sha256("\x1f".join(normal).encode("utf-8")).hexdigest()


# --- dates ---------------------------------------------------------------------------------

DATE_ORDERS = ("dmy", "mdy", "ymd")
_TIME = (
    r"(?:[T ]+\d{1,2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?"
    r"(?:\s*[AaPp][Mm])?(?:\s*(?:Z|[+-]\d{2}:?\d{2}))?)?"
)
_NUMERIC_DATE = re.compile(r"^(\d{1,4})([/.\-])(\d{1,2})\2(\d{1,4})" + _TIME + "$")
_NAMED_DATE = re.compile(r"^(\d{1,2})[ \-/]+([A-Za-z]{3,9})\.?,?[ \-/]+(\d{2,4})" + _TIME + "$")
_MONTHS = (
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
)


def _month_number(name: str) -> int | None:
    name = name.lower()
    for number, month in enumerate(_MONTHS, start=1):
        if month.startswith(name):
            return number
    return None


def _year(digits: str) -> int | None:
    if len(digits) == 2:
        year = 2000 + int(digits)
    elif len(digits) == 4:
        year = int(digits)
    else:
        return None
    return year if 1990 <= year <= 2100 else None


def parse_any_date(text: str, order: str) -> date | None:
    """A date in a common written form, or None. `order` (dmy, mdy, ymd) is how digits read.

    A year written first in four digits is always year-month-day, and a month written as a word
    needs no order. The time of day, if any, is ignored.
    """
    if order not in DATE_ORDERS:
        raise ValueError(f"unknown date order: {order!r}")
    text = text.strip()
    try:
        if m := _NUMERIC_DATE.match(text):
            a, _, b, c = m.groups()
            if len(a) == 4:
                year, month, day = _year(a), int(b), int(c)
            elif order == "dmy":
                day, month, year = int(a), int(b), _year(c)
            elif order == "mdy":
                month, day, year = int(a), int(b), _year(c)
            else:
                year, month, day = _year(a), int(b), int(c)
        elif m := _NAMED_DATE.match(text):
            day, month_name, year_text = m.groups()
            month, day, year = _month_number(month_name), int(day), _year(year_text)
        else:
            return None
        if year is None or month is None:
            return None
        return date(year, month, day)
    except ValueError:
        return None


# --- amounts -------------------------------------------------------------------------------

_CURRENCY_SYMBOLS = "£$€¥"
_COMMA_AMOUNT = re.compile(r"^(?P<sign>[+-])?(?P<int>\d{1,3}(?:\.\d{3})+|\d+)(?:,(?P<frac>\d+))?$")


def parse_any_amount(text: str, currency: str, decimal: str) -> int:
    """An amount as written in a statement, in minor units; raise `AmountError` when it is not one.

    Accepts a currency symbol, spaces, thousands separators, a leading or trailing minus and
    brackets for a negative. `decimal` says which mark is the decimal point: with "," a dot is only
    ever a thousands separator, and with "." a comma is. Nothing is guessed from the digits.
    """
    if decimal not in (".", ","):
        raise ValueError(f"unknown decimal mark: {decimal!r}")
    s = "".join(text.split())  # every kind of space, including the non-breaking ones
    for symbol in _CURRENCY_SYMBOLS:
        s = s.replace(symbol, "")
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative, s = True, s[1:-1]
    if s.endswith("-"):
        negative, s = True, s[:-1]
    if decimal == ",":
        match = _COMMA_AMOUNT.match(s)
        if not match:
            raise AmountError("not a valid amount")
        s = (match.group("sign") or "") + match.group("int").replace(".", "")
        if match.group("frac") is not None:
            s += "." + match.group("frac")
    if negative:
        if s.startswith(("+", "-")):
            raise AmountError("not a valid amount")
        s = "-" + s
    return parse_amount(s, currency)
