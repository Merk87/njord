"""Revolut account statement (PDF text) to signed transactions and balances, per currency.

A statement can hold several currencies, and each currency can have several sections (Revolut
moved its customers from an e-money account to a bank account part way through the year). Every
section shows its opening and closing balance and the balance after each row, so each one is
checked against its own rows, and a section must open where the previous one closed.
"""

import re
from dataclasses import dataclass, field
from datetime import date

from njord.documents.pdf_text import Columns, Line
from njord.history.engine import month_ends_between
from njord.imports.barclays_statement import MAX_DESCRIPTION, Statement, StatementRow
from njord.imports.snapshot_csv import ImportFormatError
from njord.money import AmountError, parse_amount

_MON = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
_FULL_NAMES = (
    "January February March April May June July August September October November December"
)
_FULL = {m: i for i, m in enumerate(_FULL_NAMES.split(), 1)}
# A negative balance is printed with its minus before the symbol ("-£5.00").
_MONEY = re.compile(r"^([-\u2212]?)([£$€])(\d[\d,]*\.\d\d)$")
_SYMBOL = {"£": "GBP", "$": "USD", "€": "EUR"}
_CURRENCY_LINE = re.compile(r"^([A-Z]{3}) Statement$")
_PART = r"([A-Z][a-z]+) (\d{1,2}), (\d{4})"
_SECTION = re.compile(rf"Account transactions from {_PART} to {_PART}")
_DAY = re.compile(r"^(\d{1,2}),$")
_YEAR = re.compile(r"^\d{4}$")
_LABELS = {
    "date": ("Date",),
    "desc": ("Description",),
    "out": ("Money", "out"),
    "in": ("Money", "in"),
    "balance": ("Balance",),
}


@dataclass
class _Row:
    line: int
    posted_on: date
    amount: int
    balance: int | None
    description: str


@dataclass
class _Section:
    currency: str
    start: date
    end: date
    opening: int | None
    closing: int | None
    rows: list[_Row] = field(default_factory=list)


def _text(line: Line) -> str:
    return " ".join(w.text for w in line)


def is_revolut(pages: list[list[Line]]) -> bool:
    lines = [_text(line) for page in pages for line in page]
    return any("Revolut" in t for t in lines) and any(_CURRENCY_LINE.match(t) for t in lines)


def _minor(token: str, currency: str) -> int:
    m = _MONEY.match(token)
    if m is None or _SYMBOL[m[2]] != currency:
        raise ImportFormatError("the statement has an amount in an unexpected currency")
    try:
        value = parse_amount(m[3].replace(",", ""), currency)
    except AmountError:
        raise ImportFormatError("the statement has an unreadable amount") from None
    return -value if m[1] else value


def _date(month: str, day: str, year: str, names: dict[str, int]) -> date:
    try:
        return date(int(year), names[month], int(day))
    except (KeyError, ValueError):
        raise ImportFormatError("the statement has an unreadable date") from None


def _sections(pages: list[list[Line]]) -> list[_Section]:
    sections: list[_Section] = []
    currency = ""
    totals: tuple[int, int] | None = None
    counter = 0
    for page in pages:
        cols: Columns | None = None
        for line in page:
            text = _text(line)
            if m := _CURRENCY_LINE.match(text):
                currency = m[1]
                continue
            if text.startswith("Total ") and currency:
                tokens = [w.text for w in line if _MONEY.match(w.text)]
                if len(tokens) == 4:
                    totals = (_minor(tokens[0], currency), _minor(tokens[3], currency))
                continue
            if m := _SECTION.search(text):
                if not currency:
                    raise ImportFormatError("a Revolut section has no currency")
                sections.append(
                    _Section(
                        currency,
                        _date(m[1], m[2], m[3], _FULL),
                        _date(m[4], m[5], m[6], _FULL),
                        totals[0] if totals else None,
                        totals[1] if totals else None,
                    )
                )
                totals = None
                continue
            header = Columns.from_header(line, _LABELS)
            if header is not None:
                cols = header
                continue
            if cols is None or not sections:
                continue
            counter += 1
            _add_line(sections[-1], line, cols, counter)
    return sections


def _add_line(section: _Section, line: Line, cols: Columns, counter: int) -> None:
    words = list(line)
    if (
        len(words) >= 3
        and words[0].text in _MON
        and _DAY.match(words[1].text)
        and _YEAR.match(words[2].text)
        and cols.starts_at(words[0], "date")
    ):
        posted = _date(words[0].text, words[1].text.rstrip(","), words[2].text, _MON)
        out = money_in = balance = None
        text: list[str] = []
        for w in words[3:]:
            if _MONEY.match(w.text):
                value = _minor(w.text, section.currency)
                if cols.right_aligned_to(w, ("balance",)):
                    balance = value
                elif cols.starts_at(w, "out"):
                    out = value
                elif cols.starts_at(w, "in"):
                    money_in = value
                else:
                    raise ImportFormatError("an amount in the statement is in an unknown column")
            else:
                text.append(w.text)
        if out is None and money_in is None:
            raise ImportFormatError("a statement row has no amount")
        amount = (money_in or 0) - (out or 0)
        section.rows.append(_Row(counter, posted, amount, balance, " ".join(text)))
    elif (
        section.rows
        and words
        and cols.starts_at(words[0], "desc")
        and not any(_MONEY.match(w.text) for w in words)
    ):  # a Reference or From line belongs to the row above
        last = section.rows[-1]
        last.description = f"{last.description} {_text(line)}"[:MAX_DESCRIPTION]


def _check(section: _Section) -> list[tuple[int, str]]:
    problems: list[tuple[int, str]] = []
    running = section.opening or 0
    for row in section.rows:
        running += row.amount
        if row.balance is not None and row.balance != running:
            problems.append((row.line, "the printed balance does not follow the amounts above it"))
            running = row.balance  # report one break, not every row after it
    if section.closing is not None and running != section.closing:
        problems.append(
            (
                section.rows[-1].line if section.rows else 0,
                "the closing balance does not match the rows read",
            )
        )
    return problems


def parse_revolut(pages: list[list[Line]]) -> dict[str, Statement]:
    sections = _sections(pages)
    if not sections:
        raise ImportFormatError("this PDF is not a Revolut statement (no transaction sections)")
    by_currency: dict[str, list[_Section]] = {}
    for section in sections:
        if section.opening is None or section.closing is None:
            raise ImportFormatError("a Revolut section has no balance summary")
        by_currency.setdefault(section.currency, []).append(section)
    result: dict[str, Statement] = {}
    for currency, group in by_currency.items():
        group.sort(key=lambda s: s.start)
        problems: list[tuple[int, str]] = []
        rows: list[StatementRow] = []
        for i, section in enumerate(group):
            problems += _check(section)
            if i and group[i - 1].closing != section.opening:
                problems.append(
                    (
                        section.rows[0].line if section.rows else 0,
                        "a section does not open where the previous one closed",
                    )
                )
            rows += [
                StatementRow(r.line, r.posted_on, r.amount, r.description) for r in section.rows
            ]
        first, last = group[0], group[-1]
        result[f"Revolut {currency}"] = Statement(
            f"Revolut {currency}",
            first.start,
            last.end,
            first.opening or 0,
            last.closing or 0,
            rows,
            problems,
            currency,
            _month_end_balances(group, first),
        )
    return result


def _month_end_balances(group: list[_Section], first: _Section) -> list[tuple[date, int]]:
    """The balance at each month end inside the period, from the running balance after each row."""
    running = first.opening or 0
    steps: list[tuple[date, int]] = []
    for section in group:
        if steps == [] and section is not first:
            running = section.opening or 0
        for row in section.rows:
            running += row.amount
            steps.append((row.posted_on, running))
    out: list[tuple[date, int]] = []
    opening = first.opening or 0
    for d in month_ends_between(first.start, group[-1].end):
        known = [balance for when, balance in steps if when <= d]
        out.append((d, known[-1] if known else opening))
    return out
