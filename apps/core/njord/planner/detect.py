"""Find payments and incomes that repeat every month in an account's history.

Integer arithmetic only. A payment is recurring when it shows up in at least three different
months with few gaps, was seen recently, and is not a movement between the household's own
accounts (those are what the planner itself recommends).
"""

import re
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from njord.reporting.internal import names_member

LOOKBACK_DAYS = 190
RECENT_DAYS = 70
MIN_MONTHS = 3
MIN_COVERAGE_PERCENT = 60
VARIABLE_PERCENT = 25
KEY_WORDS = 4
CLUSTER_PERCENT = 5  # amounts this close are the same payment
_TRANSFER_WORDS = {"TRANSFER", "SORT", "FUNDS"}


@dataclass(frozen=True)
class Tx:
    account_id: int
    on: date
    amount: int  # signed from the account holder's side: out is negative
    description: str


@dataclass(frozen=True)
class Item:
    account_id: int
    key: str
    direction: str  # "in" or "out"
    label: str  # a representative description
    amount: int  # positive minor units: the median of the last three
    day: int  # median day of the month
    months: int  # distinct months it was seen in
    last_seen: date
    variable: bool  # the amounts differ a lot from month to month
    starts: date | None = None  # not before this day (a flow that has not started yet)
    ends: date | None = (
        None  # not after this day (a flow that ends, or a payment about to be replaced)
    )


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[A-Za-z]+", text.upper()) if len(w) > 1]


def normalize(description: str) -> str:
    """A stable key: the first few words made of letters (numbers and references drop out)."""
    return " ".join(_words(description)[:KEY_WORDS])


def _month_index(d: date) -> int:
    return d.year * 12 + d.month - 1


def _months(group: list[Tx]) -> set[int]:
    return {_month_index(t.on) for t in group}


def _clusters(group: list[Tx]) -> list[list[Tx]]:
    """Payments grouped by amount, give or take a few per cent."""
    ordered = sorted(group, key=lambda t: abs(t.amount))
    clusters: list[list[Tx]] = [[ordered[0]]]
    for tx in ordered[1:]:
        base = abs(clusters[-1][0].amount)
        if (abs(tx.amount) - base) * 100 <= CLUSTER_PERCENT * base:
            clusters[-1].append(tx)
        else:
            clusters.append([tx])
    return clusters


def _recurs(group: list[Tx], today: date) -> bool:
    """Seen in enough months, with few gaps, and recently."""
    months = sorted(_months(group))
    if len(months) < MIN_MONTHS:
        return False
    span = months[-1] - months[0] + 1
    if len(months) * 100 < span * MIN_COVERAGE_PERCENT:
        return False
    return (today - max(t.on for t in group)).days <= RECENT_DAYS


def _usual_day(group: list[Tx], direction: str) -> int:
    """The day of the month it normally lands on.

    A weekend moves a payment out later and a wage in earlier, so on a tie the earlier day is
    the due day for a payment and the later one for a wage. An average would name a day on
    which nothing ever happened.
    """
    counts = Counter(t.on.day for t in group)
    sign = 1 if direction == "in" else -1
    return max(counts, key=lambda day: (counts[day], sign * day))


def _item(account_id: int, direction: str, key: str, group: list[Tx]) -> Item:
    group = sorted(group, key=lambda t: t.on)
    amounts = [abs(t.amount) for t in group]
    middle = int(statistics.median(amounts))
    spread = (max(amounts) - min(amounts)) * 100
    return Item(
        account_id,
        key,
        direction,
        Counter(t.description.strip() for t in group).most_common(1)[0][0],
        int(statistics.median(amounts[-3:])),
        _usual_day(group, direction),
        len(_months(group)),
        group[-1].on,
        spread > VARIABLE_PERCENT * max(middle, 1),
    )


def detect(txs: list[Tx], today: date, member_words: set[str]) -> list[Item]:
    """Recurring items. `member_words` are upper-case name parts of the household's members."""
    groups: dict[tuple[int, str, str], list[Tx]] = defaultdict(list)
    for tx in txs:
        if not (today - timedelta(days=LOOKBACK_DAYS) <= tx.on <= today) or tx.amount == 0:
            continue
        words = _words(tx.description)
        if not words or _TRANSFER_WORDS & set(words) or names_member(tx.description, member_words):
            continue
        direction = "in" if tx.amount > 0 else "out"
        groups[(tx.account_id, direction, normalize(tx.description))].append(tx)
    items: list[Item] = []
    for (account_id, direction, key), group in groups.items():
        # One description can hide several payments (four policies with one insurer): every
        # amount that repeats on its own is an item. If none does, the payee may have changed
        # its price or had a catch-up payment, so the whole group is judged as one bill.
        regular = sorted(
            (c for c in _clusters(group) if _recurs(c, today)),
            key=lambda c: statistics.median(abs(t.amount) for t in c),
        )
        if len(regular) > 1:
            items += [
                _item(account_id, direction, f"{key} #{n}", c)
                for n, c in enumerate(regular, start=1)
            ]
        elif regular:
            items.append(_item(account_id, direction, key, regular[0]))
        elif _recurs(group, today):
            items.append(_item(account_id, direction, key, group))
    return sorted(items, key=lambda i: (i.account_id, i.direction, -i.amount, i.key))
