"""Load a folder of statements into the database from a manifest (a JSON file next to them).

The manifest names the household members, the accounts with their owners' shares, and which
files belong to which account. It lives with the real files (outside Git), so no personal data is
kept in the code. Everything goes through the same importers as the dashboard: previews that
fail block their file, repeated loads add nothing, and the report lists files and counts only
(never descriptions or amounts).
"""

import json
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.accounts.service import (
    AccountError,
    create_account,
    create_institution,
    create_member,
)
from njord.documents.pdf_text import read_pages
from njord.history.service import BackfillError, backfill
from njord.imports import transactions as tx_import
from njord.imports.mortgage_pdf import parse_mortgage
from njord.imports.snapshot_csv import ImportBlocked, ImportFormatError
from njord.ledger.snapshots import SnapshotConflict
from njord.models import Account, HouseholdMember, Institution
from njord.mortgage import pdf_import

MAX_MANIFEST_BYTES = 100_000
MAX_MORTGAGE_BYTES = 2_000_000


class LoadError(Exception):
    """The manifest itself is wrong; nothing is loaded."""


@dataclass(frozen=True)
class FileResult:
    account: str
    file: str
    status: str  # imported | nothing new | blocked | no files
    added: int = 0
    detail: str = ""


def _manifest(path: Path) -> dict:
    try:
        if path.stat().st_size > MAX_MANIFEST_BYTES:
            raise LoadError("the manifest is too large")
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise LoadError(f"cannot read the manifest: {exc.__class__.__name__}") from None
    if not isinstance(data, dict) or not isinstance(data.get("accounts"), list):
        raise LoadError("the manifest needs an 'accounts' list")
    return data


def _member(s: Session, name: str) -> HouseholdMember:
    found = s.scalar(select(HouseholdMember).where(HouseholdMember.name == name))
    return found or create_member(s, name)


def _institution(s: Session, name: str) -> Institution:
    found = s.scalar(select(Institution).where(Institution.name == name))
    return found or create_institution(s, name)


def _account(s: Session, spec: dict, members: dict[str, HouseholdMember]) -> Account:
    name = str(spec.get("name", "")).strip()
    if not name:
        raise LoadError("every account needs a name")
    existing = s.scalar(select(Account).where(Account.name == name))
    if existing is not None:
        return existing
    owners_spec = spec.get("owners") or {}
    owners: dict[int, int] = {}
    for owner, percent in owners_spec.items():
        if owner not in members:
            raise LoadError(f"account {name!r}: owner {owner!r} is not in 'members'")
        if not isinstance(percent, int) or isinstance(percent, bool):
            raise LoadError(f"account {name!r}: shares are whole percentages")
        owners[members[owner].id] = percent * 100
    try:
        return create_account(
            s,
            institution_id=_institution(s, str(spec.get("institution", "")).strip()).id,
            name=name,
            type=str(spec.get("type", "")),
            currency=str(spec.get("currency", "GBP")),
            owners=owners,
        )
    except AccountError as exc:
        raise LoadError(f"account {name!r}: {exc}") from None


def _files(base: Path, entry: str | dict) -> tuple[list[Path], str | None]:
    pattern = entry if isinstance(entry, str) else str(entry.get("glob", ""))
    file_account = None if isinstance(entry, str) else entry.get("file_account")
    if not pattern or Path(pattern).is_absolute() or ".." in Path(pattern).parts:
        raise LoadError(f"file pattern {pattern!r} must stay inside the folder")
    found = sorted(
        p for p in base.glob(pattern) if p.is_file() and not p.is_symlink() and p.parent == base
    )
    return found, file_account


def _import_file(s: Session, account: Account, path: Path, file_account: str | None) -> int:
    data = path.read_bytes()
    if path.suffix.lower() == ".pdf" and account.type == "mortgage":
        if len(data) > MAX_MORTGAGE_BYTES:
            raise ImportFormatError("file is too large")
        plan = pdf_import.plan_import(s, account.id, parse_mortgage(read_pages(data)))
        pdf_import.apply_import(s, account.id, plan)
        return len(plan.new_snapshots)
    _, added = tx_import.commit(s, data, account.id, "auto", None, file_account, path.name)
    return added


def _history(s: Session, account: Account, recipe: dict) -> FileResult:
    try:
        with s.begin_nested():
            result = backfill(s, account, recipe)
    except (BackfillError, AccountError) as exc:
        return FileResult(account.name, "(history)", "blocked", 0, str(exc))
    return FileResult(account.name, "(history)", "estimated", result.points, result.note)


def load_manifest(s: Session, manifest_path: Path, dry_run: bool = False) -> list[FileResult]:
    """Create what is missing and import every listed file. With `dry_run` nothing is kept."""
    manifest_path = Path(manifest_path)
    base = manifest_path.parent
    spec = _manifest(manifest_path)
    members = {str(n).strip(): _member(s, str(n).strip()) for n in spec.get("members", [])}
    report: list[FileResult] = []
    for entry in spec["accounts"]:
        account = _account(s, entry, members)
        matched = False
        for item in entry.get("files", []):
            paths, file_account = _files(base, item)
            for path in paths:
                matched = True
                try:
                    with s.begin_nested():
                        added = _import_file(s, account, path, file_account)
                except (ImportBlocked, ImportFormatError, SnapshotConflict, AccountError) as exc:
                    report.append(FileResult(account.name, path.name, "blocked", 0, str(exc)))
                    continue
                status = "imported" if added else "nothing new"
                report.append(FileResult(account.name, path.name, status, added))
        if entry.get("files") and not matched:
            report.append(FileResult(account.name, "", "no files", 0, "no file matched"))
        if entry.get("history"):
            report.append(_history(s, account, entry["history"]))
    if dry_run:
        s.rollback()
    return report
