"""Closing a month: what is still missing for it, and the record that it was closed.

Closing never blocks on what is missing (the dashboard warns instead) and locks nothing.
"""

import re
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.accounts.service import AccountError
from njord.categories.service import uncategorised_payees
from njord.dates import month_end
from njord.models import Account, BalanceSnapshot, BankTransaction, Institution, MonthClose
from njord.reporting.spending import add_months, month_key

_MONTH = re.compile(r"^(\d{4})-(\d{2})$")


def parse_month(text: str) -> date:
    """The first day of a YYYY-MM month."""
    match = _MONTH.match(text)
    if match is None or not (1990 <= int(match[1]) <= 2200 and 1 <= int(match[2]) <= 12):
        raise AccountError(f"not a valid month (use YYYY-MM): {text!r}")
    return date(int(match[1]), int(match[2]), 1)


def default_month(today: date) -> date:
    """The newest month whose last day is before today: the month before this one."""
    return add_months(today, -1)


def status(s: Session, month: date, currency: str = "GBP") -> dict:
    """Per active account: a balance on the month end, and for an account whose transactions
    come from files, whether that month's are in. Plus the payees still needing a category."""
    end = month_end(month)
    accounts = [
        a
        for a in s.scalars(
            select(Account)
            .join(Institution, Institution.id == Account.institution_id)
            .where(Account.status == "active")
            .order_by(Institution.name, Account.name)
        )
        if a.opened_on is None or a.opened_on <= end
    ]
    with_balance = set(
        s.scalars(select(BalanceSnapshot.account_id).where(BalanceSnapshot.as_of == end))
    )
    from_files = set(
        s.scalars(
            select(BankTransaction.account_id).where(BankTransaction.import_batch_id.is_not(None))
        )
    )
    covered = set(
        s.scalars(
            select(BankTransaction.account_id).where(
                BankTransaction.posted_on >= month, BankTransaction.posted_on <= end
            )
        )
    ) | set(
        s.scalars(
            select(BalanceSnapshot.account_id).where(
                BalanceSnapshot.import_batch_id.is_not(None),
                BalanceSnapshot.as_of >= month,
                BalanceSnapshot.as_of <= end,
            )
        )
    )
    rows = [
        {
            "account_id": a.id,
            "name": a.name,
            "has_balance": a.id in with_balance,
            "needs_statement": a.id in from_files,
            "has_statement": a.id in covered,
        }
        for a in accounts
    ]
    closed = s.scalar(select(MonthClose).where(MonthClose.month == month_key(month)))
    done = sum(1 for r in rows if r["has_balance"])
    return {
        "month": month_key(month),
        "month_end": end,
        "closed": closed is not None,
        "closed_at": closed.closed_at if closed is not None else None,
        "accounts": rows,
        "balances_missing": len(rows) - done,
        "statements_missing": sum(
            1 for r in rows if r["needs_statement"] and not r["has_statement"]
        ),
        "payees_need_category": len(uncategorised_payees(s, end, currency, start=month)),
        "done": done,
        "total": len(rows),
    }


def close(s: Session, month: date, today: date, user_id: int | None) -> MonthClose:
    """Mark a month closed. Closing it again keeps the first record."""
    if month > today:
        raise AccountError("that month has not started yet")
    row = s.scalar(select(MonthClose).where(MonthClose.month == month_key(month)))
    if row is None:
        row = MonthClose(month=month_key(month), closed_by=user_id)
        s.add(row)
        s.flush()
    return row
