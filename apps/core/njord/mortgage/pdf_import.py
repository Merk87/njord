"""Apply a parsed mortgage summary PDF to a mortgage account: balances, rate and payment, setup.

Plan first, then apply: the plan lists what is new, what already matches, and what conflicts with
values already stored. A conflict blocks the whole import (nothing is saved); values that already
match are skipped, so importing the same file twice changes nothing.
"""

from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.imports.mortgage_pdf import MortgageDoc
from njord.ledger.snapshots import ESTIMATE_SOURCE, MARKET_SOURCE, add_snapshot
from njord.models import BalanceSnapshot, Mortgage, MortgageTerm
from njord.mortgage.service import _mortgage_account, add_term, configure

SOURCE = "mortgage_pdf"
DEFAULT_PAYMENT_DAY = 1
DEFAULT_BASIS = "daily"


@dataclass
class TermPlan:
    effective_from: date
    rate_ppm: int
    payment_minor: int
    status: str  # new | exists | conflict


@dataclass
class Plan:
    doc: MortgageDoc
    configure: tuple[int, str] | None
    new_snapshots: list[tuple[date, int]] = field(default_factory=list)
    matching_snapshots: int = 0
    conflicts: list[str] = field(default_factory=list)
    terms: list[TermPlan] = field(default_factory=list)

    @property
    def can_commit(self) -> bool:
        return not self.conflicts


def _wanted_terms(doc: MortgageDoc) -> list[tuple[date, int]]:
    """(effective_from, payment) pairs. The rate is the one the page shows, for every period."""
    if not doc.payments:
        return [(doc.as_of, doc.payment_minor)]
    first = min(when for when, _ in doc.balances)
    wanted = [(first, doc.payments[0][1]), *doc.payments[1:]]
    if wanted[-1][1] != doc.payment_minor:
        wanted.append((doc.as_of, doc.payment_minor))
    return wanted


def _basis(doc: MortgageDoc) -> str:
    """Barclays states it. Lloyds does not, but 12 months of its history match month-end
    capitalisation to within about 0.20 GBP a month (checked 2026-11-30)."""
    if doc.basis:
        return doc.basis
    return "month_end" if doc.lender == "lloyds" else DEFAULT_BASIS


def plan_import(s: Session, account_id: int, doc: MortgageDoc) -> Plan:
    _mortgage_account(s, account_id)
    existing_config = s.get(Mortgage, account_id)
    plan = Plan(
        doc,
        None if existing_config else (doc.payment_day or DEFAULT_PAYMENT_DAY, _basis(doc)),
    )
    # A reconstructed balance (an estimate) is what a real one replaces, so it never conflicts.
    stored = {
        snap.as_of: snap.amount_minor
        for snap in s.scalars(
            select(BalanceSnapshot).where(
                BalanceSnapshot.account_id == account_id,
                BalanceSnapshot.source.not_in((ESTIMATE_SOURCE, MARKET_SOURCE)),
            )
        )
    }
    for when, amount in doc.balances:
        if when not in stored:
            plan.new_snapshots.append((when, amount))
        elif stored[when] == amount:
            plan.matching_snapshots += 1
        else:
            plan.conflicts.append(f"a different balance is already recorded for {when}")
    existing = list(
        s.scalars(
            select(MortgageTerm)
            .where(MortgageTerm.account_id == account_id)
            .order_by(MortgageTerm.effective_from)
        )
    )
    for when, payment in _wanted_terms(doc):
        # What the owner (or an earlier import) already has in force on that date wins: a
        # different rate or payment is a conflict to resolve by hand, never a silent override.
        in_force = next((t for t in reversed(existing) if t.effective_from <= when), None)
        if in_force is None:
            status = "new"
        elif (in_force.annual_rate_ppm, in_force.payment_minor) == (doc.rate_ppm, payment):
            status = "exists"
        else:
            status = "conflict"
            plan.conflicts.append(
                f"a different rate or payment is already in force on {when}; delete it first "
                "if the PDF is right"
            )
        plan.terms.append(TermPlan(when, doc.rate_ppm, payment, status))
    return plan


def apply_import(s: Session, account_id: int, plan: Plan) -> None:
    if not plan.can_commit:
        from njord.imports.snapshot_csv import ImportBlocked

        raise ImportBlocked("; ".join(plan.conflicts))
    if plan.configure is not None:
        configure(s, account_id, *plan.configure)
    for when, amount in plan.new_snapshots:
        add_snapshot(s, account_id, when, amount, SOURCE)
    for term in plan.terms:
        if term.status == "new":
            add_term(s, account_id, term.effective_from, term.rate_ppm, term.payment_minor)
