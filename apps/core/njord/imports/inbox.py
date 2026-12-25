"""One place for every statement: work out what each file is and which account it belongs to.

A file names its account when its bank reference identifies one (a sort code and number). That
account is remembered from its first import; a first file from an unknown account asks which
account it is. Mortgage summaries go to the mortgage at that lender. A CSV no built-in reader
knows is read through the format saved for its bank's columns. One that no saved format reads
comes back with Njord's guess of its columns (`format_needed`), and one whose columns several
banks share asks which bank it is.

Any other file is unnamed: a Revolut statement, a Yonder CSV, a CSV with no account column or one
that says only "Current". A person's answer for it names an open account or the file is held back,
however many people the household has. In a household of more than one person its account is that
answer, else the one it carries on from (`whose.py`, `matched_by: "balance"`), else Njord asks,
offering `possible_account_ids`. The commit takes only the answer: the interface sends back the
account the preview showed. Two files with one name in an upload are left out, as one answer
would count for both.

With one person nothing is asked that the file's candidates settle: the only Yonder card, the
only Revolut account in that currency, or the only account every earlier file of a saved format
went to (`matched_by: "format"`); otherwise it asks.
"""

import json
import re
from collections import Counter
from dataclasses import dataclass, field

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from njord.accounts import service
from njord.accounts.service import AccountError
from njord.accounts.types import ACCOUNT_TYPES
from njord.documents.pdf_text import read_pages
from njord.imports import transactions as tx_import
from njord.imports import whose
from njord.imports.barclays_statement import Statement, parse_statement
from njord.imports.formats import guess_mapping
from njord.imports.mortgage_pdf import MortgageDoc, parse_mortgage
from njord.imports.revolut_statement import is_revolut, parse_revolut
from njord.imports.snapshot_csv import ImportBlocked, ImportFormatError
from njord.ledger.snapshots import SnapshotConflict
from njord.models import (
    Account,
    AccountOwner,
    BankTransaction,
    HouseholdMember,
    ImportBatch,
    ImportFormat,
    Institution,
)
from njord.mortgage import pdf_import
from njord.security.audit import record_audit

MAX_FILES = 100
MAX_TOTAL_BYTES = 60_000_000
MAX_ID = 2**63 - 1  # the largest id SQLite stores
SAME_NAME = "Two files here are called the same. Rename one and add it again."
# The reader of each kind of file that no saved format reads, as `whose` names it.
PROFILE_OF = {
    "Revolut statement": "revolut_pdf",
    "Yonder CSV": "yonder",
    "Barclays CSV": "barclays",
}
LENDER_WORDS = {"barclays": "barclays", "lloyds": "lloyds"}
# A bank's name as an institution holds it (a saved format's bank may be longer).
INSTITUTION_MAX = Institution.__table__.c.name.type.length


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
    profile: str = "auto"  # "format:<id>" when a saved format reads the file
    read_as: str | None = None  # the bank whose saved format read the file
    suggested: int | None = None  # the account to preselect when the file asks
    matched_by: str | None = None  # "format" when the format's history chose the account
    owed: bool = False  # the saved format reads the balance as money owed: a card or a loan
    statement: Statement | None = None  # a Revolut statement's part, already parsed
    covered: bool = False  # an unnamed file's target in a household of more than one person
    answered: bool = False  # a covered target whose account is the person's answer
    possible: list[int] = field(default_factory=list)  # the accounts a covered target offers
    error: str | None = None


@dataclass(frozen=True)
class Served:
    """What a saved format's earlier imports say about the account a file of it belongs to."""

    # The one account holding payments read with the format (closed accounts counted too), when
    # there is exactly one and it is still open: a file of the format goes there by itself.
    only: int | None
    # The open account of the format's most recent import that was not undone: preselected.
    latest: int | None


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
    if t.read_as:
        return t.read_as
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


def _last4(ref: str | None) -> str | None:
    """The last four digits of an account's bank reference, when it has at least four."""
    digits = re.sub(r"\D", "", ref or "")
    return digits[-4:] if len(digits) >= 4 else None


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
    """The account a file with no account of its own would be, from what the file already said.

    A file the format's history sent to an account proposes one too: the person may say it is not
    that account ("Not this account?") but a new one, such as a second person's first file. So does
    a covered target unless a person answered; its wording names no account, so none is kept."""
    if t.covered:
        if t.answered:
            return None
    elif t.account is not None and t.matched_by != "format":
        return None
    bank = _bank(t)[:INSTITUTION_MAX]
    # A saved format says its currency and, with "Card or loan", that it is a card; a bank
    # reference is kept as an account stores it.
    currency, ref = t.currency or "GBP", t.ref[:40] if t.ref else None
    kind = "credit_card" if t.owed else "current"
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
        "ref": None if t.covered else ref,
    }


def _fill_choices(db: Session, asking: list[tuple[dict, str]]) -> None:
    """Give each target (its item and the bank its file says) every active account, that bank's
    first, with who owns each and its last four digits. Two queries, however many targets."""
    if not asking:
        return
    rows = db.execute(
        select(Account, Institution.name)
        .join(Institution, Institution.id == Account.institution_id)
        .where(Account.status == "active")
        .order_by(Account.id)
    ).all()
    owners: dict[int, list[int]] = {}
    for account_id, member_id in db.execute(
        select(AccountOwner.account_id, AccountOwner.member_id)
        .join(Account, Account.id == AccountOwner.account_id)
        .where(Account.status == "active")
        .order_by(AccountOwner.member_id)
    ):
        owners.setdefault(account_id, []).append(member_id)
    every = [
        (
            {
                "id": a.id,
                "name": a.name,
                "institution": inst,
                "owners": owners.get(a.id, []),
                "last4": _last4(a.source_ref),
            },
            inst.lower(),
            a.name.lower(),
        )
        for a, inst in rows
    ]
    for item, bank in asking:
        word = bank.lower()
        ordered = sorted(every, key=lambda c: not (word in c[1] or word in c[2]))
        item["choices"] = [choice for choice, _, _ in ordered]


def _by_ref(db: Session, ref: str) -> Account | None:
    return db.scalar(select(Account).where(Account.source_ref == ref[:40]))


def _account(db: Session, account_id: int) -> Account | None:
    """The account an answer names, if there is one (an id SQLite cannot store names none)."""
    return db.get(Account, account_id) if 0 < account_id <= MAX_ID else None


def _answer(db: Session, key: str, assignments: dict) -> Account | None:
    """The open account a person's answer names, if it names one."""
    account = _account(db, int(assignments[key]))
    return account if account is not None and account.status == "active" else None


def _resolve(
    db: Session, key: str, kind: str, ref: str | None, candidates: list[Account], assignments: dict
) -> Target:
    # An answer for an unnamed statement or CSV is the account or nothing, however many people
    # the household has by now: no reference or candidate may send the file elsewhere.
    if kind != "Mortgage summary" and key in assignments and not whose.names_account(ref):
        return Target(key, kind, ref, _answer(db, key, assignments), candidates)
    account = _by_ref(db, ref) if ref else None
    if account is None and assignments.get(key):
        account = _account(db, int(assignments[key]))
    if account is None and len(candidates) == 1 and not ref:
        account = candidates[0]  # for example the only Yonder card
    if account is None and len(candidates) == 1 and ref and ref.startswith("Revolut"):
        account = candidates[0]
    return Target(key, kind, ref, account, candidates)


def _format_parser(format_id: int) -> str:
    """The parser an import batch records for a file read through a saved format."""
    return f"tx_{tx_import.FORMAT_PREFIX}{format_id}/1"


def _served(db: Session, format_id: int) -> Served:
    parser = _format_parser(format_id)
    # Every account the format served counts, closed ones too: a closed Alex and an open Sam are
    # two accounts, so the file asks rather than going to Sam's by itself.
    accounts = db.execute(
        select(BankTransaction.account_id, Account.status)
        .join(ImportBatch, ImportBatch.id == BankTransaction.import_batch_id)
        .join(Account, Account.id == BankTransaction.account_id)
        .where(ImportBatch.parser == parser)
        .distinct()
    ).all()
    only = accounts[0][0] if len(accounts) == 1 and accounts[0][1] == "active" else None
    latest = db.scalar(
        select(ImportBatch.account_id)
        .join(Account, Account.id == ImportBatch.account_id)
        .where(
            ImportBatch.parser == parser,
            ImportBatch.status != "undone",
            Account.status == "active",
        )
        .order_by(ImportBatch.id.desc())
        .limit(1)
    )
    return Served(only, latest)


def _format_targets(
    db: Session,
    name: str,
    profile: str,
    refs: list[str],
    assignments: dict,
    served: dict[int, Served],
) -> list[Target]:
    """The targets of a CSV read through a saved format (`profile` is "format:<id>")."""
    found = db.get(ImportFormat, int(profile.removeprefix(tx_import.FORMAT_PREFIX)))
    if found is None:  # `file_refs` has just read the file with it, so it is there
        raise ImportFormatError("unknown format")
    bank, kind = found.bank, f"{found.bank} CSV"
    mapping = json.loads(found.mapping)
    currency, owed = mapping.get("currency") or "GBP", mapping.get("balance_owed") is True
    # The format's earlier imports, read the first time the request meets the format, before any
    # of its files is committed: so a commit does what its preview showed, whichever file of the
    # format (with an identifier or without) comes first.
    if found.id not in served:
        served[found.id] = _served(db, found.id)
    history = served[found.id]
    if refs:
        # The file names its accounts: each is matched by its own identifier, as for any bank.
        out = []
        for ref in refs:
            t = _resolve(db, f"{name}::{ref}", kind, ref, [], assignments)
            t.use_file_account = len(refs) > 1
            t.profile, t.read_as, t.currency, t.owed = profile, bank, currency, owed
            out.append(t)
        return out
    # No identifier of its own: the person's answer, else the format's only (open) account so far.
    key = f"{name}::"
    account = _answer(db, key, assignments) if key in assignments else None
    matched_by = None
    if key not in assignments and history.only is not None:
        account, matched_by = db.get(Account, history.only), "format"
    t = Target(
        key, kind, None, account, profile=profile, read_as=bank, currency=currency, owed=owed
    )
    t.suggested = history.latest if account is None else None
    t.matched_by = matched_by if account is not None else None
    return [t]


def _choose(db: Session, data: bytes, t: Target, assignments: dict, commit: bool) -> None:
    """A covered target's account: the person's answer, else (preview only) the account the file
    carries on from, else none, with the accounts to ask about.

    A commit never looks for evidence, so it can only do what its preview showed."""
    answered = t.key in assignments
    if answered:
        account = _answer(db, t.key, assignments)
        if account is not None:
            t.account, t.answered = account, True
            return
    if t.read_as:
        profile, at_bank = t.profile, whose.at_format_bank(db, t.read_as)
    else:
        profile, at_bank = PROFILE_OF[t.kind], t.choices  # the bank's accounts, as `_at` found
    currency = t.currency or "GBP"
    among = whose.possible(db, profile, currency, t.ref, at_bank)
    file_account = t.ref if t.use_file_account else None
    try:
        facts = whose.file_facts(db, data, profile, currency, file_account, t.statement)
    except ImportFormatError:
        facts = None  # no evidence: ask, and the chosen account's preview says what is wrong
    # An answer that names no open account is asked again, never replaced by an automatic choice.
    if facts and not answered and not commit:
        t.account = whose.carries_on(db, facts, among)
        if t.account is not None:
            t.matched_by = "balance"
            return
    t.possible = [a.id for a in among.accounts]
    t.suggested = whose.likely(db, facts, among) if facts else None


def _targets(
    db: Session,
    name: str,
    data: bytes,
    assignments: dict,
    format_id: int | None = None,
    served: dict[int, Served] | None = None,
) -> list[Target]:
    if data.startswith(b"%PDF-"):
        pages = read_pages(data)
        if is_revolut(pages):
            out = []
            for ref, statement in parse_revolut(pages).items():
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
                t.statement = statement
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
    if format_id is not None and not 0 < format_id <= MAX_ID:
        raise ImportFormatError("unknown format")
    profile, refs = tx_import.file_refs(data, db, format_id)
    if profile.startswith(tx_import.FORMAT_PREFIX):
        return _format_targets(
            db, name, profile, refs, assignments, served if served is not None else {}
        )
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
            "balance_note": None,
        }
    pre = tx_import.preview(
        db, data, t.account.id, t.profile, t.ref if t.use_file_account else None
    )
    stmt = pre.statement
    if pre.counts["error"]:
        detail = _unreadable(pre.rows, pre.counts["error"])  # why the file is held back
    else:
        detail = f"{stmt.period_start.isoformat()} to {stmt.period_end.isoformat()}" if stmt else ""
    return {
        "new": pre.counts["new"],
        "duplicate": pre.counts["duplicate"],
        "error": pre.counts["error"],
        "warnings": pre.warnings,
        "can_commit": pre.can_commit,
        "detail": detail,
        # What the statement says, when the file is a statement (a CSV export is not).
        "period_start": stmt.period_start.isoformat() if stmt else None,
        "period_end": stmt.period_end.isoformat() if stmt else None,
        "end_minor": stmt.end_minor if stmt else None,
        "currency": stmt.currency if stmt else None,
        "matches": stmt.reconciles if stmt else None,
        "balances_new": stmt.balances_new if stmt else 0,
        # What happens to the file's balances, when not all are recorded: never a warning.
        "balance_note": pre.balance_note,
    }


def _unreadable(rows: list[tx_import.TxRow], errors: int) -> str:
    """Why a file with rows Njord cannot read is held back: how many, and the first one's line and
    problem. A row's message names the problem, never what its cells hold."""
    first = min((r for r in rows if r.status == "error"), key=lambda r: r.line, default=None)
    if first is None:  # rows of several accounts the file has not been split into yet
        return f"{errors} {'row' if errors == 1 else 'rows'} cannot be read"
    # A statement's own checks (its closing balance) have no line of their own.
    if errors == 1:
        where = f"line {first.line}: " if first.line > 0 else ""
    else:
        where = f"first at line {first.line}: " if first.line > 0 else "first: "
    return f"{errors} {'row' if errors == 1 else 'rows'} cannot be read ({where}{first.message})"


def _held_back(item: dict, t: Target) -> str:
    """Why a target is not imported, in the words its card gives."""
    s = item["summary"]
    if item["error"]:
        return item["error"]
    if t.mortgage is not None and s.get("warnings"):
        return s["warnings"][0]  # a balance that disagrees with one already stored
    if s.get("error") and s.get("detail"):
        return s["detail"]
    return "fix the file first"


def _result(
    status: str,
    added: int,
    message: str,
    batch_id: int | None = None,
    balances: int = 0,
    balance_note: str | None = None,
) -> dict:
    return {
        "status": status,
        "added": added,
        "message": message,
        "batch_id": batch_id,
        # The balances the import recorded, what undoing it removes besides its payments.
        "balances": balances,
        "balances_recorded": balances > 0,
        "balance_note": balance_note,
    }


def _commit(db: Session, data: bytes, t: Target, actor: int | None, name: str | None) -> dict:
    """Import one target, saying what it added: payments, and the balances it recorded."""
    if t.account is None:
        return _result("needs account", 0, "choose which account this is")
    batch_id, note = None, None
    try:
        with db.begin_nested():
            if t.mortgage is not None:
                plan = pdf_import.plan_import(db, t.account.id, t.mortgage)
                pdf_import.apply_import(db, t.account.id, plan)
                added = len(plan.new_snapshots)  # a summary brings balances only
                recorded = added
                # Audited as from the mortgage's own page (transactions audit in their commit).
                record_audit(db, actor, "mortgage.import", f"account:{t.account.id}")
            else:
                done = tx_import.commit_detailed(
                    db,
                    data,
                    t.account.id,
                    t.profile,
                    actor,
                    t.ref if t.use_file_account else None,
                    name,
                )
                added, batch_id, note = done.added, done.batch.id, done.balance_note
                recorded = done.balances_recorded
    except (ImportBlocked, ImportFormatError, SnapshotConflict, AccountError) as exc:
        return _result("blocked", 0, str(exc))
    # The commit's warnings are the preview's, already in the target's summary.
    return _result("imported" if added else "nothing new", added, "", batch_id, recorded, note)


def _format_needed(exc: tx_import.UnknownCsv) -> dict:
    """What the person needs to show Njord a CSV's columns, or to say which bank's it is: its
    header, Njord's guess (as the columns sheet's preview gives it) and the banks sharing it."""
    guess = guess_mapping(exc.csv)
    return {
        "header": exc.csv.header,
        "mapping": guess.mapping.model_dump(mode="json"),
        "check": guess.check,
        "unplaced": guess.unplaced,
        "banks": [{"id": f.id, "bank": f.bank} for f in exc.formats],
    }


def process(
    db: Session,
    files: list[tuple[str, bytes]],
    assignments: dict,
    commit: bool,
    actor: int | None,
    formats: dict[str, int] | None = None,
    skip: frozenset[str] = frozenset(),
) -> dict:
    """Analyse every file; with `commit`, import the ready ones. A bad file never stops the rest.

    `formats` names, by file name, the saved format to read a CSV with (the bank the person
    chose for columns several banks share). `skip` names, by key, the targets to leave alone: an
    earlier import already settled them, and the rest of their file is imported now."""
    if len(files) > MAX_FILES:
        raise ImportFormatError(f"too many files (maximum {MAX_FILES})")
    formats = formats or {}
    served: dict[int, Served] = {}
    asking: list[tuple[dict, str]] = []  # every target's item and its file's bank
    results = []
    several = db.scalar(select(func.count()).select_from(HouseholdMember)) > 1
    names = Counter(name for name, _ in files)
    for name, data in files:
        entry: dict = {"name": name, "error": None, "targets": [], "format_needed": None}
        results.append(entry)
        try:
            targets = _targets(db, name, data, assignments, formats.get(name), served)
        except tx_import.UnknownCsv as unknown:
            try:
                entry["format_needed"] = _format_needed(unknown)
            except ImportFormatError as exc:
                entry["error"] = str(exc)
            except ValueError:
                entry["error"] = "Njord cannot find the columns of this file"
            continue
        except (ImportFormatError, ImportBlocked) as exc:
            entry["error"] = str(exc)
            continue
        for t in targets:
            if t.key in skip:
                continue
            t.covered = several and t.mortgage is None and not whose.names_account(t.ref)
            if t.covered:
                # What the rules above chose by candidates or history does not count.
                t.account = t.matched_by = t.suggested = None
                if names[name] > 1:
                    t.error = SAME_NAME
                else:
                    _choose(db, data, t, assignments, commit)
            item = {
                "key": t.key,
                "kind": t.kind,
                "file_account": t.ref,
                "account_id": t.account.id if t.account else None,
                "account_name": t.account.name if t.account else None,
                # "balance" when the file carries on from the account, "format" when only the
                # format's history chose it: the card can offer another account.
                "matched_by": t.matched_by,
                "proposal": propose(db, t),
                "suggested_account_id": t.suggested,
                "possible_account_ids": t.possible,  # to ask about, when no account is chosen
                "choices": [],  # filled in below, once for every target
                "summary": {"read_as": t.read_as},
                "error": t.error,
            }
            try:
                item["summary"] = _summary(db, data, t) | {"read_as": t.read_as}
            except (ImportFormatError, ImportBlocked, AccountError) as exc:
                item["error"] = str(exc)
            if commit:
                ready = item["error"] is None and item["summary"].get(
                    "can_commit", t.account is None
                )
                item["result"] = (
                    _commit(db, data, t, actor, name)
                    if ready
                    else _result("blocked", 0, _held_back(item, t))
                )
            entry["targets"].append(item)
            asking.append((item, _bank(t)))
    _fill_choices(db, asking)
    return {"files": results}


def parse_assignments(text: str) -> dict:
    try:
        data = json.loads(text or "{}")
    except ValueError, RecursionError:
        raise ImportFormatError("the account choices are not valid") from None
    if not isinstance(data, dict) or not all(isinstance(v, int) for v in data.values()):
        raise ImportFormatError("the account choices are not valid")
    return data


def parse_formats(text: str) -> dict[str, int]:
    """The `formats` form field: {file name: the id of the saved format to read it with}."""
    try:
        data = json.loads(text or "{}")
    except ValueError, RecursionError:
        raise ImportFormatError("the bank choices are not valid") from None
    if not isinstance(data, dict) or not all(type(v) is int for v in data.values()):
        raise ImportFormatError("the bank choices are not valid")
    return data


def parse_skip(text: str) -> frozenset[str]:
    """The `skip` form field: the keys of the targets an import leaves alone."""
    try:
        data = json.loads(text or "[]")
    except ValueError, RecursionError:
        raise ImportFormatError("the parts to leave out are not valid") from None
    if not isinstance(data, list) or not all(isinstance(k, str) for k in data):
        raise ImportFormatError("the parts to leave out are not valid")
    return frozenset(data)


class OwnerShare(BaseModel):
    member_id: int
    share_bp: int


class ProposalIn(BaseModel):
    """A proposal as the person may have edited it, plus who owns the account."""

    name: str = Field(min_length=1, max_length=120)
    type: str
    currency: str = Field(min_length=3, max_length=3)
    institution: str = Field(min_length=1, max_length=INSTITUTION_MAX)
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
