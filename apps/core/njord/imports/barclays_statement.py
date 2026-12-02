"""Barclays monthly current-account statement (PDF text) to signed transactions.

The statement table is `Date / Description / Money out / Money in / Balance` with amounts right
aligned under their header. Several transactions can share one date (the date is printed once)
and only the last of a group shows a balance. Every printed balance is checked against the rows
so a row the reader missed or misread blocks the import instead of slipping through.
"""

import re
from dataclasses import dataclass, field
from datetime import date

from njord.documents.pdf_text import Columns, Line, Word
from njord.imports.snapshot_csv import ImportFormatError
from njord.money import AmountError, parse_amount

_MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
_AMOUNT = re.compile(r"^\d[\d,]*\.\d\d$")
_DAY = re.compile(r"^\d{1,2}$")
_PERIOD = re.compile(r"(\d{1,2}) ([A-Z][a-z]{2})(?: (\d{4}))? - (\d{1,2}) ([A-Z][a-z]{2}) (\d{4})")
_STATEMENT_DATE = re.compile(r"Statement date (\d{1,2}) ([A-Z][a-z]{2}) (\d{4})")
_FIRST_ROW = re.compile(r"^(\d{1,2}) ([A-Z][a-z]{2}) Start balance")
_ACCOUNT = re.compile(
    r"Sort [Cc]ode (\d{2}-\d{2}-\d{2})\D{0,40}?Account (?:no\.?|number) (\d{6,8})"
)
_LABELS = {
    "date": ("Date",),
    "desc": ("Description",),
    "out": ("Money", "out"),
    "in": ("Money", "in"),
    "balance": ("Balance",),
}
_STOP_PREFIXES = ("Barclays Bank UK PLC", "Page ")
MAX_DESCRIPTION = 300


@dataclass(frozen=True)
class StatementRow:
    line: int
    posted_on: date
    amount_minor: int
    description: str


@dataclass(frozen=True)
class Statement:
    account: str  # "sort-code account-number", the same shape as the CSV's Account column
    period_start: date
    period_end: date
    start_minor: int
    end_minor: int
    rows: list[StatementRow]
    problems: list[tuple[int, str]]
    currency: str = "GBP"
    # Real balances at dates inside the period (for example month ends) when the file gives them.
    balances: list[tuple[date, int]] = field(default_factory=list)


def _text(line: Line) -> str:
    return " ".join(w.text for w in line)


def _header(line: Line) -> Columns | None:
    return Columns.from_header(line, _LABELS)


def _month(name: str) -> int:
    if name not in _MONTHS:
        raise ImportFormatError("the statement has an unreadable date")
    return _MONTHS[name]


def _period(pages: list[list[Line]]) -> tuple[date, date]:
    for page in pages:
        for line in page:
            if m := _PERIOD.search(_text(line)):
                end_year = int(m[6])
                start_month = _month(m[2])
                # "23 Jan - 20 Feb 2026" prints the year once; a start month after the end month
                # means the period began in the previous year.
                start_year = int(m[3]) if m[3] else end_year - (start_month > _month(m[5]))
                try:
                    return (
                        date(start_year, start_month, int(m[1])),
                        date(end_year, _month(m[5]), int(m[4])),
                    )
                except ValueError:
                    break
    return _period_from_dates(pages)


def _period_from_dates(pages: list[list[Line]]) -> tuple[date, date]:
    """Some statements do not print the period range; use the statement date and first row."""
    end: date | None = None
    first: tuple[int, int] | None = None
    for page in pages:
        for line in page:
            text = _text(line)
            if end is None and (m := _STATEMENT_DATE.search(text)):
                end = date(int(m[3]), _month(m[2]), int(m[1]))
            if first is None and (m := _FIRST_ROW.match(text)):
                first = (int(m[1]), _month(m[2]))
    if end is None or first is None:
        raise ImportFormatError("this PDF is not a Barclays statement (no statement period)")
    year = end.year - (first[1] > end.month)
    try:
        return date(year, first[1], first[0]), end
    except ValueError:
        raise ImportFormatError("the statement has an unreadable date") from None


def _money(text: str) -> int:
    return parse_amount(text.replace(",", ""), "GBP")


def _classify(word: Word, cols: Columns) -> str | None:
    if not _AMOUNT.match(word.text):
        return None
    return cols.right_aligned_to(word, ("out", "in", "balance"))


def _year_for(day: int, month: int, start: date) -> date:
    try:
        candidate = date(start.year, month, day)
        return candidate if candidate >= start else date(start.year + 1, month, day)
    except ValueError:
        raise ImportFormatError("the statement has an unreadable date") from None


def parse_statement(pages: list[list[Line]]) -> Statement:
    period_start, period_end = _period(pages)
    account = ""
    start: int | None = None
    end: int | None = None
    rows: list[StatementRow] = []
    problems: list[tuple[int, str]] = []
    posted: date | None = None
    total = 0
    counter = 0
    saw_table = False
    done = False

    for page in pages:
        cols: Columns | None = None
        # The account is named on a page that holds the table; the cover lists several accounts.
        if not account and any(_header(line) for line in page):
            if m := _ACCOUNT.search(" ".join(_text(line) for line in page)):
                account = f"{m[1]} {m[2]}"
        for line in page:
            if cols is None:
                cols = _header(line)
                if cols is not None:
                    saw_table = True
                    continue
                continue
            if done:
                break
            counter += 1
            words = list(line)
            if _text(line).startswith(_STOP_PREFIXES):
                break
            has_date = (
                len(words) >= 2
                and _DAY.match(words[0].text) is not None
                and words[1].text in _MONTHS
                and cols.starts_at(words[0], "date")
            )
            if has_date:
                posted = _year_for(int(words[0].text), _MONTHS[words[1].text], period_start)
                if not period_start <= posted <= period_end:
                    problems.append((counter, "a row is dated outside the statement period"))
                words = words[2:]
            amounts: dict[str, int] = {}
            text_words: list[str] = []
            bad = False
            for w in words:
                kind = _classify(w, cols)
                if kind is None:
                    text_words.append(w.text)
                    continue
                try:
                    amounts[kind] = _money(w.text)
                except AmountError:
                    bad = True
            label = " ".join(text_words)
            if bad or ("out" in amounts and "in" in amounts):
                problems.append((counter, "a row has an unreadable amount"))
                continue
            if has_date and label == "Start balance" and "balance" in amounts:
                start = amounts["balance"]
                continue
            if has_date and label == "End balance" and "balance" in amounts:
                end = amounts["balance"]
                done = True
                continue
            if "out" in amounts or "in" in amounts:
                if posted is None or start is None:
                    problems.append((counter, "a row appears before the start balance"))
                    continue
                amount = -amounts["out"] if "out" in amounts else amounts["in"]
                total += amount
                rows.append(StatementRow(counter, posted, amount, label[:MAX_DESCRIPTION]))
            elif rows and not has_date and text_words and cols.starts_at(words[0], "desc"):
                last = rows[-1]  # a wrapped description or a Ref line
                joined = f"{last.description} {label}"[:MAX_DESCRIPTION]
                rows[-1] = StatementRow(last.line, last.posted_on, last.amount_minor, joined)
            if "balance" in amounts and start is not None and start + total != amounts["balance"]:
                problems.append(
                    (counter, "the printed balance does not follow the amounts above it")
                )

    if not saw_table or not account:
        raise ImportFormatError("this PDF is not a Barclays statement (no transaction table)")
    if start is None or end is None:
        raise ImportFormatError("the statement has no start or end balance")
    if start + total != end:
        problems.append((counter, "the end balance does not match the rows read"))
    return Statement(account, period_start, period_end, start, end, rows, problems)
