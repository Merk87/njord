"""Categories by who was paid. One answer for a payee fills every payment to it, now and later."""

from collections import Counter
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.accounts.service import AccountError
from njord.models import BankTransaction, CategoryRule
from njord.reporting.internal import OWN_TRANSFER
from njord.reporting.payees import payee, payee_key
from njord.reporting.spending import _month_start, window_rows

MAX_CATEGORY = 80
LOOKBACK_MONTHS = 12
USUAL = (
    "Housing",
    "Bills",
    "Insurance",
    "Finances",
    "Tax",
    "Groceries",
    "Eating Out",
    "Shopping",
    "Transport",
    "Vehicle",
    "Holiday",
    "Entertainment",
    "Personal Care",
    "Cash",
    "General",
    "Rental Income",
    "Salary",
    "Other Income",
    OWN_TRANSFER,
)
# A first guess for familiar payees, never applied without the owner saying yes. The first
# fragment found in the payee name wins.
_HINTS = (
    ("MTGES", "Housing"),
    ("MORTGAGE", "Housing"),
    ("HALIFAX", "Housing"),
    ("THAMES WATER", "Bills"),
    ("ENERGY", "Bills"),
    ("E.ON", "Bills"),
    ("EE LTD", "Bills"),
    ("HYPEROPTIC", "Bills"),
    ("TV LICENCE", "Bills"),
    ("LONDON BORO", "Bills"),
    ("ROYAL GREENWICH", "Bills"),
    ("AVIVA", "Insurance"),
    ("LV LIFE", "Insurance"),
    ("HMRC", "Tax"),
    ("KLARNA", "Finances"),
    ("IKANO", "Finances"),
    ("TANDEM", "Finances"),
    ("CREATION", "Finances"),
    ("PRTNR FIN", "Finances"),
    ("AMERICAN EXP", "Finances"),
    ("WORLD ELITE", "Finances"),
    ("YONDER", "Finances"),
    ("CASH MACHINE", "Cash"),
    ("CASH WITHDRAWAL", "Cash"),
    ("ASD WITHDRAWAL", "Cash"),
)


def suggest(key: str) -> str | None:
    return next((category for fragment, category in _HINTS if fragment in key), None)


def _clean(category: str) -> str:
    name = " ".join(category.split())
    if not name:
        raise AccountError("a category needs a name")
    if len(name) > MAX_CATEGORY:
        raise AccountError(f"a category name can have at most {MAX_CATEGORY} characters")
    return name


def categories_in_use(s: Session) -> list[str]:
    used = set(
        s.scalars(select(BankTransaction.category).where(BankTransaction.category.is_not(None)))
    )
    used |= set(s.scalars(select(CategoryRule.category)))
    return sorted({*USUAL, *(c for c in used if c)})


def uncategorised_payees(
    s: Session, end: date, currency: str = "GBP", start: date | None = None
) -> list[dict]:
    """Payees with payments that have no category, biggest first. Own transfers are left out.
    The window is the twelve months up to `end` unless `start` is given."""
    start = start or _month_start(end, LOOKBACK_MONTHS)
    candidates, internal = window_rows(s, start, end, currency)
    groups: dict[tuple[str, str], dict] = {}
    for t in candidates:
        if t.excluded or t.category or t.id in internal or not start <= t.posted_on <= end:
            continue
        direction = "in" if t.amount_minor > 0 else "out"
        key = payee_key(t.description)
        row = groups.setdefault(
            (key, direction),
            {"payee": payee(t.description), "direction": direction, "count": 0, "total_minor": 0},
        )
        row["count"] += 1
        row["total_minor"] += abs(t.amount_minor)
    ordered = sorted(groups.items(), key=lambda kv: (-kv[1]["total_minor"], kv[0]))
    return [{**row, "suggestion": suggest(key)} for (key, _), row in ordered]


def apply_rules(s: Session, account_id: int | None = None) -> int:
    """Give every payment that has no category the category its payee has a rule for."""
    rules = {r.payee_key: r.category for r in s.scalars(select(CategoryRule))}
    if not rules:
        return 0
    query = select(BankTransaction).where(BankTransaction.category.is_(None))
    if account_id is not None:
        query = query.where(BankTransaction.account_id == account_id)
    changed = 0
    for tx in s.scalars(query):
        category = rules.get(payee_key(tx.description))
        if category:
            tx.category = category
            tx.rule_applied = True
            changed += 1
    s.flush()
    return changed


def set_rule(s: Session, payee_name: str, category: str) -> int:
    """Remember a category for a payee and apply it. Returns how many payments changed.

    Payments with no category get it. If the payee already had a different rule, the payments
    that the old rule categorised move to the new one; anything the owner or the bank chose is
    left alone, even when it happens to be the same word.
    """
    key = payee_key(payee_name)
    name = _clean(category)
    rule = s.scalar(select(CategoryRule).where(CategoryRule.payee_key == key))
    old = rule.category if rule is not None else None
    if rule is None:
        s.add(CategoryRule(payee_key=key, category=name))
    else:
        rule.category = name
    s.flush()
    changed = apply_rules(s)
    if old is not None and old != name:
        for tx in s.scalars(
            select(BankTransaction).where(
                BankTransaction.category == old, BankTransaction.rule_applied.is_(True)
            )
        ):
            if payee_key(tx.description) == key:
                tx.category = name
                changed += 1
        s.flush()
    return changed


def list_rules(s: Session) -> list[dict]:
    """The payees that have been named, with what each rule covers today."""
    rules = {r.payee_key: r.category for r in s.scalars(select(CategoryRule))}
    names: dict[str, Counter[str]] = {}
    counts: Counter[str] = Counter()
    totals: Counter[str] = Counter()
    for tx in s.scalars(select(BankTransaction)):
        key = payee_key(tx.description)
        if key in rules:
            names.setdefault(key, Counter())[payee(tx.description)] += 1
            counts[key] += 1
            totals[key] += abs(tx.amount_minor)
    out = [
        {
            "payee": names[k].most_common(1)[0][0] if k in names else k.title(),
            "category": category,
            "count": counts[k],
            "total_minor": totals[k],
        }
        for k, category in rules.items()
    ]
    return sorted(out, key=lambda r: (-r["total_minor"], r["payee"]))


def mark_rule_payments(s: Session) -> int:
    """For data from before payments remembered who categorised them: a payment whose category
    equals what the rule for its payee says is taken to have come from that rule."""
    rules = {r.payee_key: r.category for r in s.scalars(select(CategoryRule))}
    marked = 0
    for tx in s.scalars(select(BankTransaction).where(BankTransaction.category.is_not(None))):
        if not tx.rule_applied and rules.get(payee_key(tx.description)) == tx.category:
            tx.rule_applied = True
            marked += 1
    s.flush()
    return marked
