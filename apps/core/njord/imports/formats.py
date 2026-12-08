"""Mappings for any bank's CSV, the balance check that proves them, and the guess.

A mapping is data: which column is the date, which are the description, where the amount is and in
which of three shapes, the running balance. It is validated by a strict schema and applied by
`read_rows`; nothing from a file or a mapping is ever evaluated. Money is integer minor units.

The balance check is the proof. Each row's amount must move the file's own running balance to the
next row's balance, whichever way round the file is written, so a wrong column, a wrong sign or a
wrong decimal mark shows up as rows that do not add up.

Nothing here logs, and row errors never repeat what was in a cell.
"""

import json
import re
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    StringConstraints,
    Tag,
    ValidationError,
    field_validator,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.dates import utc_now
from njord.imports.any_csv import (
    DATE_ORDERS,
    AnyCsv,
    header_key,
    parse_any_amount,
    parse_any_date,
)
from njord.imports.snapshot_csv import ImportFormatError
from njord.models import Account, ImportBatch, ImportFormat
from njord.money import CURRENCY_EXPONENT, AmountError
from njord.security.audit import record_audit

MAX_COLUMN_NAME = 200
MAX_DESCRIPTION_COLUMNS = 5
MAX_OUT_WORDS = 10
MAX_OUT_WORD_LENGTH = 40
MAX_BAD_LINES = 500

Column = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_COLUMN_NAME)
]
OutWord = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_OUT_WORD_LENGTH)
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class SignedAmount(_Strict):
    """One column, negative when money leaves. `flip` for files that write spending as positive."""

    signed: Column
    flip: bool = False


class SplitAmount(_Strict):
    """Money in and money out in two columns, one of them usually blank on each row."""

    money_in: Column
    money_out: Column


class DirectedAmount(_Strict):
    """An unsigned value and a column saying which way it went; `out_words` mean money out."""

    value: Column
    direction: Column
    out_words: list[OutWord] = Field(min_length=1, max_length=MAX_OUT_WORDS)


def _amount_kind(value: Any) -> str | None:
    """Which amount shape a value is, from its keys; None when it is none of them."""
    if isinstance(value, SignedAmount):
        return "signed"
    if isinstance(value, SplitAmount):
        return "split"
    if isinstance(value, DirectedAmount):
        return "directed"
    if isinstance(value, dict):
        if "signed" in value or "flip" in value:
            return "signed"
        if "money_in" in value or "money_out" in value:
            return "split"
        if "value" in value or "direction" in value or "out_words" in value:
            return "directed"
    return None


Amount = Annotated[
    Annotated[SignedAmount, Tag("signed")]
    | Annotated[SplitAmount, Tag("split")]
    | Annotated[DirectedAmount, Tag("directed")],
    Discriminator(_amount_kind),
]


class Mapping(_Strict):
    """Which column means what in one bank's CSV. The dashboard sends it; it is untrusted."""

    date: Column
    date_order: Literal["dmy", "mdy", "ymd"] = "dmy"
    description: list[Column] = Field(min_length=1, max_length=MAX_DESCRIPTION_COLUMNS)
    amount: Amount
    decimal: Literal[".", ","] = "."
    balance: Column | None = None
    account: Column | None = None
    category: Column | None = None
    currency: str = "GBP"
    balance_owed: bool = False

    @field_validator("currency")
    @classmethod
    def _known_currency(cls, value: str) -> str:
        if value not in CURRENCY_EXPONENT:
            raise ValueError("unknown currency")
        return value

    def columns(self) -> list[str]:
        """Every column the mapping names."""
        names = [self.date, *self.description]
        if isinstance(self.amount, SignedAmount):
            names.append(self.amount.signed)
        elif isinstance(self.amount, SplitAmount):
            names += [self.amount.money_in, self.amount.money_out]
        else:
            names += [self.amount.value, self.amount.direction]
        names += [name for name in (self.balance, self.account, self.category) if name]
        return names

    @classmethod
    def for_header(cls, data: dict, header: list[str]) -> Mapping:
        """Validate `data` and check every column it names is in `header`; `ValueError` if not."""
        mapping = cls.model_validate(data)
        known = {cell.strip().lower() for cell in header}
        for name in mapping.columns():
            if name.strip().lower() not in known:
                raise ValueError(f"the file has no column {name!r}")
        return mapping


def _lookup(keys: list[str]) -> dict[str, int]:
    """Column name (lower case, trimmed) to the index of its first column."""
    index: dict[str, int] = {}
    for position, key in enumerate(keys):
        index.setdefault(key.strip().lower(), position)
    return index


def column_roles(mapping: Mapping, header: list[str]) -> list[str | None]:
    """One role per header column: what the mapping uses it for, or None when it is not used."""
    index = _lookup(header)
    roles: list[str | None] = [None] * len(header)

    def put(name: str | None, role: str) -> None:
        position = index.get((name or "").strip().lower())
        if position is not None and roles[position] is None:
            roles[position] = role

    put(mapping.date, "date")
    amount = mapping.amount
    if isinstance(amount, SignedAmount):
        put(amount.signed, "signed")
    elif isinstance(amount, SplitAmount):
        put(amount.money_in, "money_in")
        put(amount.money_out, "money_out")
    else:
        put(amount.value, "value")
        put(amount.direction, "direction")
    put(mapping.balance, "balance")
    put(mapping.account, "account")
    put(mapping.category, "category")
    for name in mapping.description:
        put(name, "description")
    return roles


# --- reading rows --------------------------------------------------------------------------


@dataclass(frozen=True)
class ReadRow:
    line: int  # the line in the file where the row starts
    posted_on: date | None
    description: str
    amount_minor: int | None  # negative when money leaves, from the holder's side
    balance_minor: int | None
    account: str  # the bank's account column, "" when the mapping has none
    category: str | None
    error: str | None  # what is wrong with the row, never the cell's text


class _Missing(Exception):
    """A cell that is blank where the mapping needs one."""


def _position(index: dict[str, int], name: str | None) -> int | None:
    if name is None:
        return None
    position = index.get(name.strip().lower())
    if position is None:
        raise ValueError(f"the file has no column {name!r}")
    return position


def read_rows(csv: AnyCsv, mapping: Mapping) -> list[ReadRow]:
    """Read every row through `mapping`. A bad row gets an `error`; it never stops the others.

    Raises `ValueError` when the mapping names a column the file does not have.
    """
    index = _lookup(csv.keys)
    date_at = _position(index, mapping.date)
    description_at = [_position(index, name) for name in mapping.description]
    balance_at = _position(index, mapping.balance)
    account_at = _position(index, mapping.account)
    category_at = _position(index, mapping.category)
    amount = mapping.amount
    if isinstance(amount, SignedAmount):
        signed_at = _position(index, amount.signed)
    elif isinstance(amount, SplitAmount):
        in_at, out_at = _position(index, amount.money_in), _position(index, amount.money_out)
    else:
        value_at, direction_at = _position(index, amount.value), _position(index, amount.direction)
        out_words = {word.strip().lower() for word in amount.out_words}
    width = len(csv.header)

    def money(text: str) -> int:
        return parse_any_amount(text, mapping.currency, mapping.decimal)

    rows: list[ReadRow] = []
    for line, cells in csv.rows:
        error: str | None = None
        if len(cells) > width and any(cell.strip() for cell in cells[width:]):
            error = "the row has more cells than the header"
        have = min(len(cells), width)

        def at(position: int, cells=cells, have=have) -> str:
            return cells[position].strip() if position < have else ""

        posted_on = parse_any_date(at(date_at), mapping.date_order)
        if posted_on is None and error is None:
            error = "the date is missing" if not at(date_at) else "the date is not readable"

        amount_minor: int | None = None
        try:
            if isinstance(amount, SignedAmount):
                text = at(signed_at)
                if not text:
                    raise _Missing("the amount is missing")
                amount_minor = money(text)
                if amount.flip:
                    amount_minor = -amount_minor
            elif isinstance(amount, SplitAmount):
                money_in, money_out = at(in_at), at(out_at)
                if not money_in and not money_out:
                    raise _Missing("the amount is missing")
                amount_minor = abs(money(money_in) if money_in else 0) - abs(
                    money(money_out) if money_out else 0
                )
            else:
                text, direction = at(value_at), at(direction_at).lower()
                if not text:
                    raise _Missing("the amount is missing")
                if not direction:
                    raise _Missing("the direction is missing")
                amount_minor = abs(money(text))
                if direction in out_words:
                    amount_minor = -amount_minor
        except _Missing as missing:
            error = error or str(missing)
        except AmountError:
            error = error or "the amount is not readable"

        balance_minor: int | None = None
        if balance_at is not None and at(balance_at):
            try:
                balance_minor = money(at(balance_at))
            except AmountError:
                error = error or "the balance is not readable"

        rows.append(
            ReadRow(
                line=line,
                posted_on=posted_on,
                description=" ".join(at(position) for position in description_at if at(position)),
                amount_minor=amount_minor,
                balance_minor=balance_minor,
                account=at(account_at) if account_at is not None else "",
                category=(at(category_at) or None) if category_at is not None else None,
                error=error,
            )
        )
    return rows


# --- the balance check ---------------------------------------------------------------------


@dataclass(frozen=True)
class BalanceCheck:
    state: str  # "ok" (every pair adds up), "bad" (some do not), "none" (nothing to compare)
    checked: int  # pairs of neighbouring rows compared
    bad: int  # pairs that do not add up
    newest_first: bool  # the order that matched: True when the file runs newest to oldest
    bad_lines: list[int] = field(default_factory=list)  # file lines of those rows, at most 500


def _usable(row: ReadRow) -> bool:
    return (
        row.error is None
        and row.posted_on is not None
        and row.amount_minor is not None
        and row.balance_minor is not None
    )


def _pairs(rows: list[ReadRow]) -> list[tuple[ReadRow, ReadRow]]:
    """Neighbouring usable rows of one account. A skipped row breaks the chain: what it moved
    is unknown, so nothing is compared across it."""
    previous: dict[str, ReadRow | None] = {}
    pairs: list[tuple[ReadRow, ReadRow]] = []
    for row in rows:
        before = previous.get(row.account)
        if _usable(row):
            if before is not None:
                pairs.append((before, row))
            previous[row.account] = row
        else:
            previous[row.account] = None
    return pairs


def balance_check(rows: list[ReadRow], owed: bool) -> BalanceCheck:
    """Does each row's amount move the running balance to the next row's balance?

    The balance moves by the amount, or by minus the amount when `owed` (the balance of a card or
    a loan is what is owed, so spending raises it). Both orders are tried; the one that fits more
    pairs wins, oldest first on a tie. Rows with an error or no balance are skipped, not bad.
    """
    pairs = _pairs(rows)
    if not pairs:
        return BalanceCheck(state="none", checked=0, bad=0, newest_first=False)
    sign = -1 if owed else 1
    # Oldest first, the later row's amount moves the balance on from the earlier row; newest
    # first, the earlier row (the newer) is the one whose amount led to its own balance.
    oldest = [
        (later.balance_minor - earlier.balance_minor == sign * later.amount_minor, later)
        for earlier, later in pairs
    ]
    newest = [
        (newer.balance_minor - older.balance_minor == sign * newer.amount_minor, newer)
        for newer, older in pairs
    ]
    newest_first = sum(ok for ok, _ in newest) > sum(ok for ok, _ in oldest)
    chosen = newest if newest_first else oldest
    bad_lines = [row.line for ok, row in chosen if not ok]
    return BalanceCheck(
        state="ok" if not bad_lines else "bad",
        checked=len(chosen),
        bad=len(bad_lines),
        newest_first=newest_first,
        bad_lines=bad_lines[:MAX_BAD_LINES],
    )


# --- the guess -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Guess:
    mapping: Mapping
    check: list[str]  # fields the guess is not sure of, for the person to confirm
    unplaced: list[str]  # header columns the mapping does not use


# Header names, lower case, with brackets dropped and anything but letters and digits as a space.
DATE_NAMES = (
    "date",
    "transaction date",
    "posted date",
    "posting date",
    "date posted",
    "posted",
    "booking date",
    "completed date",
    "trans date",
    "settlement date",
    "value date",
)
DESCRIPTION_NAMES = (
    "description",
    "transaction description",
    "details",
    "transaction details",
    "narrative",
    "merchant",
    "payee",
    "name",
    "memo",
    "reference",
)
SIGNED_NAMES = ("amount", "transaction amount", "net amount", "amount gbp", "value")
MONEY_IN_NAMES = (
    "paid in",
    "money in",
    "credit",
    "credit amount",
    "credits",
    "deposits",
    "in",
)
MONEY_OUT_NAMES = (
    "paid out",
    "money out",
    "debit",
    "debit amount",
    "debits",
    "withdrawals",
    "out",
)
VALUE_NAMES = ("value", "amount", "transaction amount", "amount gbp")
DIRECTION_NAMES = (
    "direction",
    "type",
    "transaction type",
    "debit credit",
    "credit debit",
    "dr cr",
    "cr dr",
    "in out",
)
BALANCE_NAMES = ("balance", "running balance", "closing balance", "balance after transaction")
ACCOUNT_NAMES = ("account", "account number", "account name", "account id")
CATEGORY_NAMES = ("category",)

OUT_WORDS = ("debit", "dr", "out", "withdrawal", "paid out", "spend", "purchase")
IN_WORDS = ("credit", "cr", "in", "deposit", "receipt", "income", "paid in")
MIN_NAMED_SHARE = (1, 2)  # a column placed by its name must read on at least half its cells
MIN_SHARE = (9, 10)  # a column placed by its values must read on at least 90% of its cells
# The only names `Guess.check` uses; the dashboard reads them.
CANONICAL_CHECK = (
    "date",
    "date_order",
    "description",
    "amount",
    "direction",
    "out_words",
    "balance",
    "decimal",
    "currency",
)


def _norm(name: str) -> str:
    plain = re.sub(r"\([^)]*\)", " ", name.lower())
    return " ".join(re.sub(r"[^a-z0-9]+", " ", plain).split())


def _share_at_least(good: int, total: int, share: tuple[int, int]) -> bool:
    return total > 0 and good * share[1] >= total * share[0]


class _Columns:
    """The columns of a file as text, with what the guess needs to know about each."""

    def __init__(self, csv: AnyCsv) -> None:
        self.header = csv.header
        self.names = [_norm(cell) for cell in csv.header]
        seen: set[str] = set()
        self.usable: list[int] = []
        for i, cell in enumerate(csv.header):
            if cell and len(cell) <= MAX_COLUMN_NAME and csv.keys[i] not in seen:
                self.usable.append(i)
            seen.add(csv.keys[i])
        # Cells by column, for the columns the guess can use only.
        self.cells: dict[int, list[str]] = {
            i: [(cells[i].strip() if i < len(cells) else "") for _, cells in csv.rows]
            for i in self.usable
        }

    def named(self, synonyms: tuple[str, ...]) -> list[int]:
        """Usable columns whose name is a synonym, in the order of the synonyms."""
        found: list[int] = []
        for synonym in synonyms:
            for i in self.usable:
                if self.names[i] == synonym and i not in found:
                    found.append(i)
                    break
        return found

    def filled(self, i: int) -> list[str]:
        return [cell for cell in self.cells[i] if cell]


def _date_reading(values: list[str]) -> tuple[str, bool, int, int]:
    """The date order that reads most of `values`, whether the day/month reading is a coin toss,
    and how many values read, out of how many."""
    filled = [value for value in values if value]
    counts = {
        order: sum(parse_any_date(v, order) is not None for v in filled) for order in DATE_ORDERS
    }
    best = max(counts.values())
    chosen = next(order for order in ("dmy", "mdy", "ymd") if counts[order] == best)
    rivals = [o for o in DATE_ORDERS if o != chosen and counts[o] == best and best > 0]
    ambiguous = any(
        parse_any_date(v, chosen) != parse_any_date(v, rival) for v in filled for rival in rivals
    )
    return chosen, ambiguous, best, len(filled)


def _amount_reads(values: list[str], decimal: str) -> tuple[int, int]:
    good = 0
    filled = [v for v in values if v]
    for value in filled:
        try:
            parse_any_amount(value, "GBP", decimal)
            good += 1
        except AmountError:
            pass
    return good, len(filled)


def guess_mapping(csv: AnyCsv) -> Guess:
    """A proposed mapping for a file, deterministic, and the fields it is not sure of.

    Names come first (synonym lists), then values (a date column must read on most rows, money
    columns must parse). The decimal mark is decided once for the amount and balance columns
    together, never per value. The sign of a single amount column, and whether the balance is
    what is owed, are decided by the balance check; anything the file cannot prove is in `check`.
    """
    cols = _Columns(csv)
    if not cols.usable:
        raise ImportFormatError("this file has no columns Njord can use")
    check: set[str] = set()
    used: set[int] = set()
    has_rows = bool(csv.rows)

    # --- the date, by name then by value ---
    date_at: int | None = None
    date_order, date_ambiguous = "dmy", False
    named = cols.named(DATE_NAMES)
    for i in [*named, *[j for j in cols.usable if j not in named]]:
        order, ambiguous, good, total = _date_reading(cols.cells[i])
        sure = _share_at_least(good, total, MIN_SHARE)
        if sure or (i in named and _share_at_least(good, total, MIN_NAMED_SHARE)):
            date_at, date_order, date_ambiguous = i, order, ambiguous
            if not sure or i not in named:
                check.add("date")
            break
    if date_at is None:
        check.add("date")
        date_at = named[0] if named else None
        if date_at is not None and has_rows:
            date_order, date_ambiguous = _date_reading(cols.cells[date_at])[:2]
    if date_ambiguous:
        check.add("date_order")
    if date_at is not None:
        used.add(date_at)
    elif has_rows:
        check.add("date_order")

    # --- which columns carry money, and the decimal mark for all of them at once ---
    in_names, out_names = cols.named(MONEY_IN_NAMES), cols.named(MONEY_OUT_NAMES)
    split = (in_names[0], out_names[0]) if in_names and out_names else None
    direction_at = next((i for i in cols.named(DIRECTION_NAMES) if i not in used), None)
    value_names = [i for i in cols.named(VALUE_NAMES) if i not in used]
    balance_names = [i for i in cols.named(BALANCE_NAMES) if i not in used]
    pool = [i for i in (*(split or ()), *value_names[:1], *balance_names[:1]) if i not in used]
    if not pool:
        pool = [i for i in cols.usable if i not in used]
    dot_good = comma_good = 0
    for i in pool:
        dot_good += _amount_reads(cols.cells[i], ".")[0]
        comma_good += _amount_reads(cols.cells[i], ",")[0]
    decimal = "," if comma_good > dot_good else "."

    def reads(i: int) -> bool:
        good, total = _amount_reads(cols.cells[i], decimal)
        return total == 0 or _share_at_least(good, total, MIN_NAMED_SHARE)

    # --- the balance column ---
    balance_at = next((i for i in balance_names if reads(i)), None)
    if balance_at is not None:
        good, total = _amount_reads(cols.cells[balance_at], decimal)
        if total and not _share_at_least(good, total, MIN_SHARE):
            check.add("balance")
        used.add(balance_at)

    # --- the amount, in one of three shapes ---
    shape: str | None = None
    out_words: list[str] = []
    if split is not None and not (set(split) & used) and all(reads(i) for i in split):
        shape = "split"
        used.update(split)
    elif direction_at is not None and value_names:
        direction_values = {v.lower() for v in cols.filled(direction_at)}
        value_at = next((i for i in value_names if i != direction_at), None)
        directions_fit = direction_values and direction_values <= {*OUT_WORDS, *IN_WORDS}
        if (
            value_at is not None
            and directions_fit
            and direction_values & set(OUT_WORDS)
            and reads(value_at)
            and not any(v.lstrip().startswith(("-", "(")) for v in cols.filled(value_at))
        ):
            shape = "directed"
            out_words = sorted(direction_values & set(OUT_WORDS))
            used.update((value_at, direction_at))
    signed_at: int | None = None
    if shape is None:
        candidates = [i for i in cols.named(SIGNED_NAMES) if i not in used and reads(i)]
        if candidates:
            signed_at = candidates[0]
        else:
            check.add("amount")
            for i in cols.usable:
                good, total = _amount_reads(cols.cells[i], decimal)
                if i not in used and i != date_at and _share_at_least(good, total, MIN_SHARE):
                    signed_at = i
                    break
        if signed_at is not None:
            shape = "signed"
            used.add(signed_at)

    # --- the description, the account and the category ---
    description_at = next((i for i in cols.named(DESCRIPTION_NAMES) if i not in used), None)
    if description_at is None:
        check.add("description")
        best_score = 0
        for i in cols.usable:
            if i in used:
                continue
            filled = cols.filled(i)
            score = len({v for v in filled if not _looks_numeric(v, decimal)})
            if score > best_score:
                description_at, best_score = i, score
    if description_at is not None:
        used.add(description_at)
    account_at = next((i for i in cols.named(ACCOUNT_NAMES) if i not in used), None)
    if account_at is not None:
        used.add(account_at)
    category_at = next((i for i in cols.named(CATEGORY_NAMES) if i not in used), None)
    if category_at is not None:
        used.add(category_at)

    # --- anything still missing gets the first unused column, to check ---
    def spare() -> int:
        for i in cols.usable:
            if i not in used:
                used.add(i)
                return i
        return cols.usable[0] if cols.usable else 0

    if date_at is None:
        check.update(("date", "date_order"))
        date_at = spare()
    if description_at is None:
        check.add("description")
        description_at = spare()
    if shape is None:
        check.add("amount")
        signed_at, shape = spare(), "signed"

    def name(i: int) -> str:
        return cols.header[i]

    def build(amount: dict, owed: bool) -> Mapping:
        return Mapping.model_validate(
            {
                "date": name(date_at),
                "date_order": date_order,
                "description": [name(description_at)],
                "amount": amount,
                "decimal": decimal,
                "balance": name(balance_at) if balance_at is not None else None,
                "account": name(account_at) if account_at is not None else None,
                "category": name(category_at) if category_at is not None else None,
                "balance_owed": owed,
            }
        )

    if shape == "split":
        amount: dict = {"money_in": name(split[0]), "money_out": name(split[1])}
    elif shape == "directed":
        amount = {
            "value": name(value_at),
            "direction": name(direction_at),
            "out_words": out_words,
        }
    else:
        amount = {"signed": name(signed_at), "flip": False}

    mapping = build(amount, False)
    if balance_at is not None and has_rows:
        mapping, trouble = _prove(csv, mapping, shape)
        check.update(trouble)
    elif shape == "signed":
        check.add("amount")  # nothing in the file says which sign is spending
    if shape == "directed" and (balance_at is None or "amount" in check):
        check.add("out_words")  # which words mean money out is unproven
    if shape == "signed":
        check.add("amount")  # one signed column: only the person can say what a positive means
    if not any(row.error is None for row in read_rows(csv, mapping)):
        # No rows, or none that reads: nothing is confirmed, so everything applicable is to check.
        check.update(("date", "date_order", "description", "amount", "decimal", "currency"))
        if mapping.balance:
            check.add("balance")
        if shape == "directed":
            check.update(("direction", "out_words"))

    unplaced = [
        cell
        for cell, role in zip(csv.header, column_roles(mapping, csv.header), strict=True)
        if cell and role is None
    ]
    return Guess(
        mapping=mapping,
        check=[field_name for field_name in CANONICAL_CHECK if field_name in check],
        unplaced=unplaced,
    )


def _looks_numeric(text: str, decimal: str) -> bool:
    try:
        parse_any_amount(text, "GBP", decimal)
        return True
    except AmountError:
        return parse_any_date(text, "dmy") is not None


def _prove(csv: AnyCsv, mapping: Mapping, shape: str) -> tuple[Mapping, set[str]]:
    """Settle the sign and `balance_owed` with the balance check; say what it could not prove.

    The check only proves how flip and owed relate (the same sums come out for flip with owed as
    for neither), so which pair is right is a reading of the amounts: spending is the commoner
    sign. A reading other than the plain one is always put to the person.
    """
    rows = read_rows(csv, mapping)
    flipped = [
        replace(r, amount_minor=-r.amount_minor if r.amount_minor is not None else None)
        for r in rows
    ]
    variants = [(False, False), (True, False), (False, True), (True, True)]
    if shape != "signed":
        variants = [(False, False), (False, True)]
    results = {}
    for flip, owed in variants:
        results[(flip, owed)] = balance_check(flipped if flip else rows, owed)
    trouble: set[str] = set()
    passing = [v for v in variants if results[v].state == "ok"]
    if not passing:
        usable = [v for v in variants if results[v].checked]
        trouble.add("amount")
        if not usable:
            return mapping, trouble  # nothing to compare: the plain reading, to check
        flip, owed = min(usable, key=lambda v: (results[v].bad * 1000) // results[v].checked)
    elif shape != "signed":
        flip, owed = passing[0]
    else:
        amounts = [r.amount_minor for r in rows if r.amount_minor]
        positive = sum(a > 0 for a in amounts)
        negative = sum(a < 0 for a in amounts)
        if (False, False) in passing:  # flip and owed agree: an ordinary account or a flipped card
            flip = positive >= 2 * negative and positive >= 2
            owed = flip
        else:  # they differ: a flipped asset or a card whose spending is already negative
            flip = positive > negative
            owed = not flip
    if flip:
        trouble.add("amount")
    if owed:
        trouble.add("balance")  # is this a card or a loan?
    updated = mapping.model_copy(update={"balance_owed": owed})
    if flip and isinstance(mapping.amount, SignedAmount):
        flipped_amount = mapping.amount.model_copy(update={"flip": True})
        updated = updated.model_copy(update={"amount": flipped_amount})
    return updated, trouble


# --- the preview ---------------------------------------------------------------------------

PREVIEW_ROWS = 20
PREVIEW_RAW_ROWS = 5
MAX_DIRECTION_VALUES = 20
MAX_BANK_LENGTH = 120
MAX_MAPPING_TEXT = 20_000


def mapping_from_json(text: str, header: list[str]) -> Mapping:
    """A mapping the person sent as JSON text, checked against the file's header.

    Raises `ImportFormatError` with a plain message that never repeats anything from the file.
    """
    if len(text) > MAX_MAPPING_TEXT:
        raise ImportFormatError("the mapping is too long")
    try:
        data = json.loads(text)
    except ValueError:
        raise ImportFormatError("the mapping is not valid JSON") from None
    if not isinstance(data, dict):
        raise ImportFormatError("the mapping must be an object")
    try:
        return Mapping.for_header(data, header)
    except ValidationError as exc:
        # Field names and messages only: the error's input values are left out.
        places = sorted({".".join(str(p) for p in e["loc"]) or "mapping" for e in exc.errors()})
        raise ImportFormatError("the mapping is not valid: " + ", ".join(places)) from None
    except ValueError as exc:
        raise ImportFormatError(f"the mapping is not valid: {exc}") from None


def _date_cells(csv: AnyCsv, mapping: Mapping) -> list[str]:
    at = _lookup(csv.keys).get(mapping.date.strip().lower())
    if at is None:
        return []
    cells = (cells[at].strip() for _, cells in csv.rows if at < len(cells))
    return [cell for cell in cells if cell]


def date_summary(csv: AnyCsv, mapping: Mapping) -> dict:
    """The first and last dates under the mapping's order, and under the other reading.

    `both_ways` when every date cell reads in both day-first and month-first and at least one of
    them gives a different date under each: the person should look at the dates and say which way
    round they are written. `other_*` are the first and last dates of the other reading.
    """
    order = mapping.date_order
    other_order = {"dmy": "mdy", "mdy": "dmy"}.get(order)
    cells = _date_cells(csv, mapping)
    chosen = [parse_any_date(cell, order) for cell in cells]
    read = [d for d in chosen if d is not None]
    summary = {
        "both_ways": False,
        "first": min(read).isoformat() if read else None,
        "last": max(read).isoformat() if read else None,
        "other_first": None,
        "other_last": None,
    }
    if other_order is None or not cells:
        return summary
    others = [parse_any_date(cell, other_order) for cell in cells]
    if any(a is None or b is None for a, b in zip(chosen, others, strict=True)):
        return summary
    if all(a == b for a, b in zip(chosen, others, strict=True)):
        return summary
    summary.update(
        both_ways=True, other_first=min(others).isoformat(), other_last=max(others).isoformat()
    )
    return summary


def _direction_values(csv: AnyCsv, mapping: Mapping) -> list[str]:
    if not isinstance(mapping.amount, DirectedAmount):
        return []
    at = _lookup(csv.keys).get(mapping.amount.direction.strip().lower())
    if at is None:
        return []
    seen: dict[str, None] = {}
    for _, cells in csv.rows:
        if at < len(cells) and cells[at].strip():
            seen.setdefault(cells[at].strip(), None)
            if len(seen) >= MAX_DIRECTION_VALUES:
                break
    return list(seen)


def build_preview(csv: AnyCsv, mapping: Mapping | None) -> dict:
    """What the "Show Njord the columns" sheet shows: the mapping read over the file's rows.

    With no `mapping`, Njord's guess is used (and says what it is unsure of). Cell contents reach
    the response only as values the person is looking at; row errors never repeat them.
    """
    if mapping is None:
        guess = guess_mapping(csv)
        mapping, check, unplaced = guess.mapping, guess.check, guess.unplaced
        roles = column_roles(mapping, csv.header)
    else:
        roles = column_roles(mapping, csv.header)
        check = []
        unplaced = [name for name, role in zip(csv.header, roles, strict=True) if role is None]
    rows = read_rows(csv, mapping)
    balance = balance_check(rows, mapping.balance_owed)
    width = len(csv.header)
    return {
        "header": csv.header,
        "mapping": mapping.model_dump(mode="json"),
        "check": check,
        "unplaced": unplaced,
        "rows": [
            {
                "line": r.line,
                "posted_on": r.posted_on.isoformat() if r.posted_on else None,
                "description": r.description,
                "amount_minor": r.amount_minor,
                "balance_minor": r.balance_minor,
                "error": r.error,
            }
            for r in rows[:PREVIEW_ROWS]
        ],
        "row_count": len(rows),
        "errors": sum(r.error is not None for r in rows),
        "balance_check": {
            "state": balance.state,
            "checked": balance.checked,
            "bad": balance.bad,
            "bad_lines": balance.bad_lines,
        },
        "columns": [{"name": n, "role": r} for n, r in zip(csv.header, roles, strict=True)],
        "direction_values": _direction_values(csv, mapping),
        "dates": date_summary(csv, mapping),
        "raw_rows": [(cells + [""] * width)[:width] for _, cells in csv.rows[:PREVIEW_RAW_ROWS]],
    }


# --- stored formats ------------------------------------------------------------------------


class FormatExists(Exception):
    """The bank already has a format for this header."""


def formats_for(db: Session, key: str) -> list[ImportFormat]:
    """The formats stored for a header (see `header_key`), oldest first."""
    return list(
        db.scalars(
            select(ImportFormat).where(ImportFormat.header_key == key).order_by(ImportFormat.id)
        )
    )


def save_format(
    db: Session, bank: str, csv: AnyCsv, mapping: Mapping, actor: int | None
) -> ImportFormat:
    """Store how `bank`'s CSV with this header is read. `ImportFormatError` for a bad bank name;
    `FormatExists` when the bank already has this header."""
    bank = bank.strip()
    if not bank:
        raise ImportFormatError("give the bank's name")
    if len(bank) > MAX_BANK_LENGTH:
        raise ImportFormatError(f"the bank's name is longer than {MAX_BANK_LENGTH} characters")
    key = header_key(csv.keys)
    if any(f.bank.lower() == bank.lower() for f in formats_for(db, key)):
        raise FormatExists(f"Njord already knows {bank}'s CSV")
    made = ImportFormat(
        bank=bank,
        header_key=key,
        header=json.dumps(csv.header),
        mapping=mapping.model_dump_json(),
        created_by=actor,
        created_at=utc_now(),
    )
    db.add(made)
    db.flush()
    record_audit(db, actor, "import.format.add", f"import_format:{made.id}", {"format": made.id})
    return made


def delete_format(db: Session, format_id: int, actor: int | None) -> bool:
    """Forget a format; payments already imported with it stay. False when there is none."""
    found = db.get(ImportFormat, format_id)
    if found is None:
        return False
    db.delete(found)
    db.flush()
    record_audit(
        db, actor, "import.format.delete", f"import_format:{format_id}", {"format": format_id}
    )
    return True


def format_usage(db: Session, format_ids: list[int]) -> dict[int, dict]:
    """For each format: how many imported files used it (undone ones do not count) and the
    names of the accounts they went into."""
    usage = {i: {"files": 0, "accounts": []} for i in format_ids}
    parsers = {f"tx_format:{i}/1": i for i in format_ids}
    if not parsers:
        return usage
    batches = db.execute(
        select(ImportBatch.parser, ImportBatch.account_id).where(
            ImportBatch.parser.in_(list(parsers)), ImportBatch.status != "undone"
        )
    ).all()
    accounts: dict[int, set[int]] = {i: set() for i in format_ids}
    for parser, account_id in batches:
        usage[parsers[parser]]["files"] += 1
        if account_id is not None:
            accounts[parsers[parser]].add(account_id)
    names = dict(
        db.execute(
            select(Account.id, Account.name).where(
                Account.id.in_({a for ids in accounts.values() for a in ids})
            )
        ).all()
    )
    for i, ids in accounts.items():
        usage[i]["accounts"] = sorted(names[a] for a in ids if a in names)
    return usage
