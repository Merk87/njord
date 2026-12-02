"""One box to find an account, a payee, a category or a page. Plain text matching, no more
than the other endpoints already show."""

from collections import Counter

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.api.deps import AuthContext, auth, get_db
from njord.models import Account, BankTransaction, CategoryRule, Institution
from njord.reporting.payees import payee

router = APIRouter(tags=["search"])
LIMIT = 5
PAGES = (
    ("/", "Overview"),
    ("/flow", "Money flow"),
    ("/inbox", "Inbox"),
    ("/accounts", "Accounts"),
    ("/transactions", "Transactions"),
    ("/transactions/spending", "Spending"),
    ("/cash-plan", "Cash plan"),
    ("/plan", "Plan"),
    ("/settings", "Settings"),
)


def _first(found: list[tuple[str, dict]], wanted: str) -> list[dict]:
    """Matches that start with the text first, then the rest, in the order given; at most five."""
    ordered = sorted(found, key=lambda m: not m[0].casefold().startswith(wanted))
    return [item for _, item in ordered[:LIMIT]]


@router.get("/search")
def search(
    q: str = Query(min_length=1, max_length=100),
    _: AuthContext = Depends(auth),
    db: Session = Depends(get_db),
):
    wanted = q.strip().casefold() or q.casefold()
    accounts = [
        (name, {"id": account_id, "label": name, "detail": institution})
        for account_id, name, institution in db.execute(
            select(Account.id, Account.name, Institution.name)
            .join(Institution, Institution.id == Account.institution_id)
            .order_by(Account.name, Account.id)
        )
        if wanted in name.casefold() or wanted in institution.casefold()
    ]
    counts = Counter(payee(d) for d in db.scalars(select(BankTransaction.description)))
    payees = [
        (name, {"id": name, "label": name})
        for name, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        if wanted in name.casefold()
    ]
    names = set(
        db.scalars(select(BankTransaction.category).where(BankTransaction.category.is_not(None)))
    ) | set(db.scalars(select(CategoryRule.category)))
    categories = [
        (name, {"id": name, "label": name})
        for name in sorted(n for n in names if n)
        if wanted in name.casefold()
    ]
    pages = [
        (label, {"id": path, "label": label}) for path, label in PAGES if wanted in label.casefold()
    ]
    return {
        "accounts": _first(accounts, wanted),
        "payees": _first(payees, wanted),
        "categories": _first(categories, wanted),
        "pages": _first(pages, wanted),
    }
