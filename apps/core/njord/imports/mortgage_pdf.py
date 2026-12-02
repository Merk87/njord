"""Mortgage summary PDFs (Barclays "Mortgage Summary", Lloyds "View Product Details") to figures.

Only numbers and dates are kept: names, addresses and account numbers printed on the page are
never read into the result. PDF text is untrusted input.
"""

import re
from dataclasses import dataclass
from datetime import date

from njord.documents.pdf_text import Line
from njord.imports.snapshot_csv import ImportFormatError
from njord.money import AmountError, RateError, parse_amount, parse_percent_ppm

_MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
_POUNDS = r"\xa3\s?([\d,]+\.\d\d)"
_BARCLAYS_TODAY = re.compile(r"Today: \w{3} ([A-Z][a-z]{2}) (\d{1,2}) [\d:]+ \w+ (\d{4})")
_BARCLAYS_ACTIVITY = re.compile(r"^(\d{2})/(\d{2})/(\d{4}) Instalment due")
_LLOYDS_BALANCE = re.compile(r"^" + _POUNDS + r" as at (\d{1,2}) ([A-Z][a-z]{2}) (\d{4})")
_LLOYDS_ROW = re.compile(r"^(\d{2}) ([A-Z][a-z]{2}) (\d{2}) (.+?) ([\d,]+\.\d\d) ([\d,]+\.\d\d)$")
_LLOYDS_DATED = re.compile(r"^\d{2} [A-Z][a-z]{2} \d{2} ")


@dataclass(frozen=True)
class MortgageDoc:
    lender: str
    as_of: date
    balance_minor: int
    payment_minor: int
    rate_ppm: int
    payment_day: int | None
    basis: str | None  # "daily" only when the page says so
    balances: list[tuple[date, int]]  # dated balances, oldest first, always ending at as_of
    payments: list[tuple[date, int]]  # when each payment amount first appears, oldest first


def _money(text: str) -> int:
    try:
        return parse_amount(text.replace(",", ""), "GBP")
    except AmountError:
        raise ImportFormatError("the mortgage PDF has an unreadable amount") from None


def _day(day: str, month: str, year: int) -> date:
    try:
        return date(year, _MONTHS[month], int(day))
    except (KeyError, ValueError):
        raise ImportFormatError("the mortgage PDF has an unreadable date") from None


def _find(pattern: str, lines: list[str]) -> re.Match[str] | None:
    return next((m for text in lines if (m := re.search(pattern, text))), None)


def _rate(match: re.Match[str] | None) -> int:
    if match is None:
        raise ImportFormatError("the mortgage PDF does not show an interest rate")
    try:
        return parse_percent_ppm(match.group(1))
    except RateError:
        raise ImportFormatError("the mortgage PDF has an unreadable interest rate") from None


def _barclays(lines: list[str]) -> MortgageDoc:
    today = _find(_BARCLAYS_TODAY.pattern, lines)
    balance = _find(r"Mortgage balance " + _POUNDS, lines)
    payment = _find(r"Monthly payment " + _POUNDS, lines)
    if not (today and balance and payment):
        raise ImportFormatError("the mortgage summary is missing its balance, payment or date")
    as_of = _day(today[2], today[1], int(today[3]))
    days = [int(m[1]) for text in lines if (m := _BARCLAYS_ACTIVITY.match(text))]
    common = max(set(days), key=days.count) if days else None
    amount = _money(balance[1])
    return MortgageDoc(
        "barclays",
        as_of,
        amount,
        _money(payment[1]),
        _rate(_find(r"Current interest rate (\d+(?:\.\d+)?)%", lines)),
        common if common is not None and 1 <= common <= 28 else None,
        "daily" if any("Interest charged Daily" in text for text in lines) else None,
        [(as_of, amount)],
        [],
    )


def _lloyds(lines: list[str]) -> MortgageDoc:
    head = next((m for text in lines if (m := _LLOYDS_BALANCE.match(text))), None)
    payment = _find(_POUNDS + r" Current monthly payment", lines)
    if not (head and payment):
        raise ImportFormatError("the mortgage page is missing its balance or payment")
    as_of = _day(head[2], head[3], int(head[4]))
    due = _find(r"Next payment due on (\d{1,2})", lines)
    seen: dict[date, int] = {}  # the page lists newest first; the first row of a day is its last
    debits: list[tuple[date, int]] = []
    listed: list[tuple[int, int]] = []  # (amount, balance after), newest first
    for text in lines:
        row = _LLOYDS_ROW.match(text)
        if row is None:
            if _LLOYDS_DATED.match(text):
                raise ImportFormatError("a transaction row on the mortgage page could not be read")
            continue
        when = _day(row[1], row[2], 2000 + int(row[3]))
        amount, balance = _money(row[5]), _money(row[6])
        listed.append((amount, balance))
        seen.setdefault(when, balance)
        if row[4] == "Direct Debit":
            debits.append((when, amount))
    # Each balance must differ from the one listed after it (older) by that row's amount; a row
    # that was misread or skipped breaks the chain.
    for (amount, balance), (_, older) in zip(listed, listed[1:], strict=False):
        if abs(balance - older) != amount:
            raise ImportFormatError("the balances on the mortgage page do not follow the amounts")
    seen.setdefault(as_of, _money(head[1]))
    balances = sorted(seen.items())
    payments: list[tuple[date, int]] = []
    for when, amount in sorted(debits):
        if not payments or payments[-1][1] != amount:
            payments.append((when, amount))
    day = int(due[1]) if due and 1 <= int(due[1]) <= 28 else None
    return MortgageDoc(
        "lloyds",
        as_of,
        _money(head[1]),
        _money(payment[1]),
        _rate(_find(r"INTEREST RATE AS AT .+? (\d+(?:\.\d+)?)%", lines)),
        day,
        None,
        balances,
        payments,
    )


def parse_mortgage(pages: list[list[Line]]) -> MortgageDoc:
    lines = [" ".join(w.text for w in line) for page in pages for line in page]
    text = "\n".join(lines)
    if "Mortgage Summary" in text and "Mortgage balance" in text:
        return _barclays(lines)
    if (
        "Lloyds Bank -" in text
        and "View Product Details" in text
        and "Current monthly payment" in text
    ):
        return _lloyds(lines)
    raise ImportFormatError("this PDF is not a Barclays or Lloyds mortgage summary")
