"""Which transactions are money moving between the household's own accounts.

Such a movement shows on both sides (an outgoing row in one account, an incoming row in the
other) and is neither income nor spending. Two signs identify it: a payment to or from a
household member by name, and an outgoing row with an incoming row of exactly the same amount in
a different account a few days apart.
"""

import re
from dataclasses import dataclass
from datetime import date

from njord.reporting.payees import payee

PAIR_WINDOW_DAYS = 4
# The category the owner gives to money that is theirs moving around in a way pairing cannot see
# (a card cash-out through PayPal, say). It is left out of income and spending.
OWN_TRANSFER = "Own transfer"


@dataclass(frozen=True)
class Row:
    id: int
    account_id: int
    on: date
    amount: int
    currency: str
    description: str


GENERIC_WORDS = {
    "BANK",
    "LTD",
    "LIMITED",
    "PLC",
    "GROUP",
    "THE",
    "AND",
    "SAVINGS",
    "BUILDING",
    "SOCIETY",
}


def name_words(names: list[str]) -> set[str]:
    """Upper-case words of at least three letters, leaving out words every bank shares."""
    return {
        w
        for n in names
        for w in re.findall(r"[A-Za-z]+", n.upper())
        if len(w) >= 3 and w not in GENERIC_WORDS
    }


# A payee with one of these is a business, not a person, even when it carries a member's name.
BUSINESS_WORDS = {
    "LTD", "LIMITED", "PLC", "LLP", "LLC", "INC", "CO", "COMPANY", "SERVICES", "SERVICE",
    "STORES", "STORE", "SHOP", "CAFE", "RESTAURANT", "BAR", "GROUP", "BANK", "PLUMBING", "BAKERY",
}  # fmt: skip


def names_member(description: str, member_words: set[str]) -> bool:
    """Whether the payee reads as a household member: their name leads a short, person-like
    payee ("Alex Smith"). A shop or firm that merely contains the name ("Alex's Bakery", "Sam
    Plumbing Ltd") is not the member."""
    tokens = payee(description).upper().split()
    if not tokens or len(tokens) > 4 or BUSINESS_WORDS & set(tokens):
        return False
    return bool(member_words & set(tokens[:3]))


def sort_codes(references: list[str | None]) -> set[str]:
    """The sort codes ("20-00-00") at the start of the accounts' bank references."""
    found = (re.match(r"\d\d-\d\d-\d\d", ref or "") for ref in references)
    return {m.group(0) for m in found if m}


def internal_ids(
    rows: list[Row],
    member_words: set[str],
    own_sort_codes: frozenset[str] | set[str] = frozenset(),
    institution_words: frozenset[str] | set[str] = frozenset(),
) -> set[int]:
    """A row is internal when it names a household member, goes to an institution that only
    holds the household's savings, or names one of its own sort codes, or pairs with an opposite
    row of the same amount in another account."""
    named = {
        r.id
        for r in rows
        if names_member(r.description, member_words)
        or institution_words & set(re.findall(r"[A-Za-z]+", r.description.upper()))
    }
    to_own = {r.id for r in rows if any(code in r.description for code in own_sort_codes)}
    internal = named | to_own
    incoming: dict[tuple[str, int], list[Row]] = {}
    for r in sorted(rows, key=lambda r: (r.on, r.id)):
        if r.amount > 0:
            incoming.setdefault((r.currency, r.amount), []).append(r)
    used: set[int] = set()
    # Every outgoing row looks for the row that arrived on the other side, even when it is already
    # known to be a movement (it names a member, a savings institution or an own sort code), and
    # an incoming row that names a member is still the other side of a payment: otherwise one side
    # of the transfer would count as income or spending. Each incoming row pairs once.
    for out in sorted((r for r in rows if r.amount < 0), key=lambda r: (r.on, r.id)):
        best: Row | None = None
        for candidate in incoming.get((out.currency, -out.amount), []):
            if candidate.id in used or candidate.account_id == out.account_id:
                continue
            gap = abs((candidate.on - out.on).days)
            if gap <= PAIR_WINDOW_DAYS and (best is None or gap < abs((best.on - out.on).days)):
                best = candidate
        if best is not None:
            used.add(best.id)
            internal |= {out.id, best.id}
    return internal
