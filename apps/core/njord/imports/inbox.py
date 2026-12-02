"""One place for every statement: work out what each file is and which account it belongs to.

An account is recognised by the bank's own identifier remembered from its first import (a sort
code and number, or "Revolut GBP"); a first file from an unknown account asks which account it is
and remembers the answer. Mortgage summaries go to the mortgage at that lender, a Yonder CSV to
the Yonder card. Nothing is guessed when there is more than one candidate.
"""

import json
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.accounts.service import AccountError
from njord.documents.pdf_text import read_pages
from njord.imports import transactions as tx_import
from njord.imports.barclays_statement import parse_statement
from njord.imports.mortgage_pdf import MortgageDoc, parse_mortgage
from njord.imports.revolut_statement import is_revolut, parse_revolut
from njord.imports.snapshot_csv import ImportBlocked, ImportFormatError
from njord.ledger.snapshots import SnapshotConflict
from njord.models import Account, Institution
from njord.mortgage import pdf_import
from njord.security.audit import record_audit

MAX_FILES = 100
MAX_TOTAL_BYTES = 60_000_000
LENDER_WORDS = {"barclays": "barclays", "lloyds": "lloyds"}


@dataclass
class Target:
    key: str
    kind: str
    ref: str | None
    account: Account | None
    choices: list[Account] = field(default_factory=list)
    use_file_account: bool = False
    mortgage: MortgageDoc | None = None
    currency: str | None = None


def _at(
    db: Session, word: str, types: tuple[str, ...], currency: str | None = None
) -> list[Account]:
    rows = db.execute(
        select(Account, Institution.name)
        .join(Institution, Institution.id == Account.institution_id)
        .where(Account.type.in_(types), Account.status == "active")
        .order_by(Account.id)
    )
    return [
        a
        for a, inst in rows
        if word in inst.lower() or word in a.name.lower()
        if currency is None or a.currency == currency
    ]


def _by_ref(db: Session, ref: str) -> Account | None:
    return db.scalar(select(Account).where(Account.source_ref == ref[:40]))


def _resolve(
    db: Session, key: str, kind: str, ref: str | None, candidates: list[Account], assignments: dict
) -> Target:
    account = _by_ref(db, ref) if ref else None
    if account is None and assignments.get(key):
        account = db.get(Account, int(assignments[key]))
    if account is None and len(candidates) == 1 and not ref:
        account = candidates[0]  # for example the only Yonder card
    if account is None and len(candidates) == 1 and ref and ref.startswith("Revolut"):
        account = candidates[0]
    return Target(key, kind, ref, account, candidates)


def _targets(db: Session, name: str, data: bytes, assignments: dict) -> list[Target]:
    if data.startswith(b"%PDF-"):
        pages = read_pages(data)
        if is_revolut(pages):
            out = []
            for ref in parse_revolut(pages):
                currency = ref.split()[-1]
                t = _resolve(
                    db,
                    f"{name}::{ref}",
                    "Revolut statement",
                    ref,
                    _at(db, "revolut", ("current",), currency),
                    assignments,
                )
                t.use_file_account, t.currency = True, currency
                out.append(t)
            return out
        try:
            doc = parse_mortgage(pages)
        except ImportFormatError:
            doc = None
        if doc is not None:
            t = _resolve(
                db,
                f"{name}::",
                "Mortgage summary",
                None,
                _at(db, LENDER_WORDS[doc.lender], ("mortgage",)),
                assignments,
            )
            t.mortgage = doc
            return [t]
        try:
            statement = parse_statement(pages)
        except ImportFormatError:
            raise ImportFormatError(
                "this PDF is not a Barclays or Revolut statement or a mortgage summary"
            ) from None
        return [
            _resolve(
                db,
                f"{name}::{statement.account}",
                "Barclays statement",
                statement.account,
                _at(db, "barclays", ("current",)),
                assignments,
            )
        ]
    profile, refs = tx_import.file_refs(data)
    if profile == "yonder":
        return [
            _resolve(
                db,
                f"{name}::",
                "Yonder CSV",
                None,
                _at(db, "yonder", ("credit_card",)),
                assignments,
            )
        ]
    out = []
    for ref in refs or [""]:
        t = _resolve(
            db,
            f"{name}::{ref}",
            "Barclays CSV",
            ref or None,
            _at(db, "barclays", ("current",)),
            assignments,
        )
        t.use_file_account = len(refs) > 1
        out.append(t)
    return out


def _summary(db: Session, data: bytes, t: Target) -> dict:
    if t.account is None:
        return {}
    if t.mortgage is not None:
        doc = t.mortgage
        plan = pdf_import.plan_import(db, t.account.id, doc)
        return {
            "new": len(plan.new_snapshots),
            "duplicate": plan.matching_snapshots,
            "error": len(plan.conflicts),
            "warnings": plan.conflicts,
            "can_commit": plan.can_commit,
            "detail": f"balance {doc.balance_minor} on {doc.as_of.isoformat()}",
            "period_start": min(on for on, _ in doc.balances).isoformat()
            if doc.balances
            else doc.as_of.isoformat(),
            "period_end": doc.as_of.isoformat(),
            "end_minor": doc.balance_minor,
            "currency": t.account.currency,
            "matches": None,  # a summary lists no payments to check against
            "balances_new": len(plan.new_snapshots),
        }
    pre = tx_import.preview(db, data, t.account.id, "auto", t.ref if t.use_file_account else None)
    stmt = pre.statement
    return {
        "new": pre.counts["new"],
        "duplicate": pre.counts["duplicate"],
        "error": pre.counts["error"],
        "warnings": pre.warnings,
        "can_commit": pre.can_commit,
        "detail": f"{stmt.period_start.isoformat()} to {stmt.period_end.isoformat()}"
        if stmt
        else "",
        # What the statement says, when the file is a statement (a CSV export is not).
        "period_start": stmt.period_start.isoformat() if stmt else None,
        "period_end": stmt.period_end.isoformat() if stmt else None,
        "end_minor": stmt.end_minor if stmt else None,
        "currency": stmt.currency if stmt else None,
        "matches": stmt.reconciles if stmt else None,
        "balances_new": stmt.balances_new if stmt else 0,
    }


def _commit(db: Session, data: bytes, t: Target, actor: int | None) -> dict:
    if t.account is None:
        return {"status": "needs account", "added": 0, "message": "choose which account this is"}
    try:
        with db.begin_nested():
            if t.mortgage is not None:
                plan = pdf_import.plan_import(db, t.account.id, t.mortgage)
                pdf_import.apply_import(db, t.account.id, plan)
                added = len(plan.new_snapshots)
                # Audited as from the mortgage's own page (transactions audit in their commit).
                record_audit(db, actor, "mortgage.import", f"account:{t.account.id}")
            else:
                _, added = tx_import.commit(
                    db, data, t.account.id, "auto", actor, t.ref if t.use_file_account else None
                )
    except (ImportBlocked, ImportFormatError, SnapshotConflict, AccountError) as exc:
        return {"status": "blocked", "added": 0, "message": str(exc)}
    return {"status": "imported" if added else "nothing new", "added": added, "message": ""}


def process(
    db: Session, files: list[tuple[str, bytes]], assignments: dict, commit: bool, actor: int | None
) -> dict:
    """Analyse every file; with `commit`, import the ready ones. A bad file never stops the rest."""
    if len(files) > MAX_FILES:
        raise ImportFormatError(f"too many files (maximum {MAX_FILES})")
    results = []
    for name, data in files:
        entry: dict = {"name": name, "error": None, "targets": []}
        try:
            targets = _targets(db, name, data, assignments)
        except (ImportFormatError, ImportBlocked) as exc:
            entry["error"] = str(exc)
            results.append(entry)
            continue
        for t in targets:
            item = {
                "key": t.key,
                "kind": t.kind,
                "file_account": t.ref,
                "account_id": t.account.id if t.account else None,
                "account_name": t.account.name if t.account else None,
                "choices": [{"id": c.id, "name": c.name} for c in t.choices],
                "summary": {},
                "error": None,
            }
            try:
                item["summary"] = _summary(db, data, t)
            except (ImportFormatError, ImportBlocked, AccountError) as exc:
                item["error"] = str(exc)
            if commit:
                ready = item["error"] is None and item["summary"].get(
                    "can_commit", t.account is None
                )
                item["result"] = (
                    _commit(db, data, t, actor)
                    if ready
                    else {
                        "status": "blocked",
                        "added": 0,
                        "message": item["error"] or "fix the file first",
                    }
                )
            entry["targets"].append(item)
        results.append(entry)
    return {"files": results}


def parse_assignments(text: str) -> dict:
    try:
        data = json.loads(text or "{}")
    except ValueError:
        raise ImportFormatError("the account choices are not valid") from None
    if not isinstance(data, dict) or not all(isinstance(v, int) for v in data.values()):
        raise ImportFormatError("the account choices are not valid")
    return data
