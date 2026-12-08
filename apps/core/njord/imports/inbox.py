"""One place for every statement: work out what each file is and which account it belongs to.

An account is recognised by the bank's own identifier remembered from its first import (a sort
code and number, or "Revolut GBP"); a first file from an unknown account asks which account it is
and remembers the answer. Mortgage summaries go to the mortgage at that lender, a Yonder CSV to
the Yonder card. Nothing is guessed when there is more than one candidate.
"""

import json
import re
from dataclasses import dataclass, field

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from njord.accounts import service
from njord.accounts.service import AccountError
from njord.accounts.types import ACCOUNT_TYPES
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


def _bank(t: Target) -> str:
    """The institution a file says it comes from."""
    if t.kind == "Revolut statement":
        return "Revolut"
    if t.kind == "Yonder CSV":
        return "Yonder"
    if t.mortgage is not None:
        return t.mortgage.lender.title()
    return "Barclays"


def _last_four(ref: str | None) -> str | None:
    digits = re.sub(r"\D", "", ref.split()[-1]) if ref and ref.split() else ""
    return digits[-4:] or None


def _unique_name(db: Session, institution: str, base: str) -> str:
    inst = db.scalar(select(Institution).where(func.lower(Institution.name) == institution.lower()))
    if inst is None:
        return base
    taken = {
        n.lower() for n in db.scalars(select(Account.name).where(Account.institution_id == inst.id))
    }
    name, n = base, 1
    while name.lower() in taken:
        n += 1
        name = f"{base} {n}"
    return name


def propose(db: Session, t: Target) -> dict | None:
    """The account a file with no account of its own would be, from what the file already said."""
    if t.account is not None:
        return None
    bank = _bank(t)
    currency, kind, ref = "GBP", "current", t.ref
    if t.kind == "Revolut statement":
        # "Revolut GBP" names a currency, not an account or a person: it is never stored.
        currency, base, ref = t.currency or "GBP", t.ref or "Revolut", None
    elif t.kind == "Yonder CSV":
        kind, base = "credit_card", "Yonder card"
    elif t.mortgage is not None:
        kind, base = "mortgage", f"{bank} mortgage"
    else:
        last = _last_four(t.ref)
        base = f"{bank} \u2022\u2022{last}" if last else f"{bank} account"
    return {
        "institution": bank,
        "type": kind,
        "currency": currency,
        "name": _unique_name(db, bank, base)[:120],
        "ref": ref,
    }


def _choices(db: Session, t: Target) -> list[dict]:
    """Every active account, the file's bank first."""
    word = _bank(t).lower()
    rows = db.execute(
        select(Account, Institution.name)
        .join(Institution, Institution.id == Account.institution_id)
        .where(Account.status == "active")
        .order_by(Account.id)
    ).all()
    rows.sort(key=lambda r: not (word in r[1].lower() or word in r[0].name.lower()))
    return [{"id": a.id, "name": a.name, "institution": inst} for a, inst in rows]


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


def _commit(db: Session, data: bytes, t: Target, actor: int | None, name: str | None) -> dict:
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
                    db,
                    data,
                    t.account.id,
                    "auto",
                    actor,
                    t.ref if t.use_file_account else None,
                    name,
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
                "proposal": propose(db, t),
                "suggested_account_id": None,  # Task 5
                "choices": _choices(db, t),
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
                    _commit(db, data, t, actor, name)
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


class OwnerShare(BaseModel):
    member_id: int
    share_bp: int


class ProposalIn(BaseModel):
    """A proposal as the person may have edited it, plus who owns the account."""

    name: str = Field(min_length=1, max_length=120)
    type: str
    currency: str = Field(min_length=3, max_length=3)
    institution: str = Field(min_length=1, max_length=100)
    ref: str | None = Field(default=None, max_length=40)
    owners: list[OwnerShare] = Field(min_length=1)


def create_from_proposal(db: Session, body: ProposalIn, actor: int) -> Account:
    """Create the account a file proposed; later files naming `ref` find it by themselves."""
    if body.type not in ACCOUNT_TYPES:
        raise AccountError(f"unknown account type: {body.type!r}")
    name, institution = body.name.strip(), body.institution.strip()
    if not name or not institution:
        raise AccountError("the name and the bank cannot be empty")
    ids = [o.member_id for o in body.owners]
    if len(set(ids)) != len(ids):
        raise service.OwnershipError("each owner may be listed only once")
    ref = body.ref.strip()[:40] if body.ref and body.ref.strip() else None
    if ref and db.scalar(select(Account.id).where(Account.source_ref == ref).limit(1)):
        raise ImportBlocked("another account already uses that bank reference")
    with db.begin_nested():
        inst = db.scalar(
            select(Institution).where(func.lower(Institution.name) == institution.lower())
        )
        if inst is None:
            inst = service.create_institution(db, institution)
            record_audit(db, actor, "institution.create", f"institution:{inst.id}")
        elif db.scalar(
            select(Account.id).where(
                Account.institution_id == inst.id, func.lower(Account.name) == name.lower()
            )
        ):
            raise ImportBlocked(f"{inst.name} already has an account called {name}")
        account = service.create_account(
            db,
            institution_id=inst.id,
            name=name,
            type=body.type,
            currency=body.currency,
            owners={o.member_id: o.share_bp for o in body.owners},
        )
        account.source_ref = ref
        record_audit(db, actor, "account.create", f"account:{account.id}", {"type": account.type})
    return account
