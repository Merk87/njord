"""Command line: python -m njord.cli <command>. Secrets are prompted for, never taken from argv."""

import argparse
import getpass
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import select

from njord.accounts.people import MIN_PASSWORD, add_person, add_sign_in, clean_name
from njord.accounts.service import AccountError
from njord.config import Settings
from njord.db import engine_at, session_scope
from njord.exportbackup import BackupError, backup_encrypted, restore_encrypted
from njord.loader import LoadError, load_manifest
from njord.models import HouseholdMember
from njord.seed import SeedRefused, seed_demo

# Inside the package, so an installed Njord (the desktop app's) carries them; pyproject.toml lists
# them as package data.
MIGRATIONS = Path(__file__).resolve().parent / "migrations"


def upgrade_schema(db_path: Path) -> None:
    """Create the schema, or bring it up to date, with the Alembic migrations."""
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    command.upgrade(cfg, "head")


def _fail(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return 1


def _new_secret(prompt: Callable[[str], str], label: str, minimum: int) -> str | None:
    first = prompt(f"{label}: ")
    if len(first) < minimum:
        print(f"error: must be at least {minimum} characters", file=sys.stderr)
        return None
    if prompt(f"Repeat {label.lower()}: ") != first:
        print("error: entries do not match", file=sys.stderr)
        return None
    return first


def main(argv: Sequence[str] | None = None, prompt: Callable[[str], str] = getpass.getpass) -> int:
    parser = argparse.ArgumentParser(prog="njord")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db", help="create or upgrade the database schema")
    sub.add_parser("seed-demo", help="fill an empty database with synthetic demo data")
    user = sub.add_parser("create-user", help="create a sign-in for a household member")
    user.add_argument("--username", required=True)
    user.add_argument("--member", required=True, help="household member name")
    load = sub.add_parser("load-files", help="import a folder of statements listed in a manifest")
    load.add_argument("--manifest", required=True, help="JSON file next to the statements")
    load.add_argument(
        "--dry-run", action="store_true", help="show what would be added, save nothing"
    )
    sub.add_parser("fetch-fx", help="download the missing daily exchange rates now")
    backup = sub.add_parser("backup", help="write an encrypted backup")
    backup.add_argument("--out", required=True)
    restore = sub.add_parser("restore", help="restore an encrypted backup to a new file")
    restore.add_argument("--from", dest="source", required=True)
    restore.add_argument("--to", required=True)
    args = parser.parse_args(argv)

    settings = Settings()
    db_path = settings.db_path

    if args.cmd == "init-db":
        upgrade_schema(db_path)
        print(f"database ready at {db_path}")
        return 0

    if args.cmd == "seed-demo":
        try:
            with engine_at(db_path) as engine, session_scope(engine) as s:
                seed_demo(s)
        except SeedRefused as exc:
            return _fail(str(exc))
        print("demo data created (synthetic; flagged as demo in the dashboard)")
        return 0

    if args.cmd == "load-files":
        try:
            with engine_at(db_path) as engine, session_scope(engine) as s:
                report = load_manifest(s, Path(args.manifest), dry_run=args.dry_run)
        except LoadError as exc:
            return _fail(str(exc))
        print("dry run: nothing was saved" if args.dry_run else "loaded")
        for r in report:
            note = f"  {r.detail}" if r.detail else ""
            print(f"{r.status:<12} {r.added:>5}  {r.account} / {r.file}{note}")
        return 0

    if args.cmd == "fetch-fx":
        from njord.fx.schedule import run_once

        with engine_at(db_path) as engine:
            result = run_once(engine, settings.reporting_currency)
        print(f"{result.added} rates added")
        for problem in result.errors:
            print(f"problem: {problem}", file=sys.stderr)
        return 1 if result.errors else 0

    if args.cmd == "create-user":
        password = _new_secret(prompt, "Password", MIN_PASSWORD)
        if password is None:
            return 1
        try:
            with engine_at(db_path) as engine, session_scope(engine) as s:
                # The same rules as the browser for names, usernames and passwords
                member = s.scalar(
                    select(HouseholdMember).where(HouseholdMember.name == clean_name(args.member))
                ) or add_person(s, args.member)
                add_sign_in(s, member.id, args.username, password)
        except AccountError as exc:
            return _fail(str(exc))
        print(f"user {args.username!r} created")
        return 0

    try:
        if args.cmd == "backup":
            phrase = _new_secret(prompt, "Backup passphrase", 12)
            if phrase is None:
                return 1
            backup_encrypted(db_path, args.out, phrase)
            print(f"encrypted backup written to {args.out}")
            return 0
        if args.cmd == "restore":
            restore_encrypted(args.source, args.to, prompt("Backup passphrase: "))
            print(f"restored to {args.to}")
            return 0
    except BackupError as exc:
        return _fail(str(exc))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
