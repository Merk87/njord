"""Data portability: JSON/CSV export and encrypted, verified backups (ADR 0005).

Encryption uses AES-256-GCM with a key derived from the passphrase by scrypt (both from the
`cryptography` library). Credentials (user accounts, sessions) are never exported.

File format 2: MAGIC2, one byte log2(N), 16-byte salt, 12-byte nonce, ciphertext. The scrypt cost is
stored in the file so it can be raised later without breaking old backups; N=2**17, r=8, p=1 is
OWASP's minimum recommendation for scrypt. Format 1 (N=2**15, fixed) is still read.
"""

import csv
import io
import os
import sqlite3
import tempfile
from datetime import date, datetime
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.models import Account, BalanceSnapshot, Base, Institution
from njord.money import format_amount

SCHEMA_VERSION = 1
MAGIC_V1 = b"NJORDBAK1"
MAGIC = b"NJORDBAK2"
SALT_LEN, NONCE_LEN = 16, 12
SCRYPT_LOG_N = 17
SCRYPT_N = 2**SCRYPT_LOG_N
MAX_LOG_N = 20  # a tampered header must not make restore allocate gigabytes
MIN_PASSPHRASE = 12
EXCLUDED_TABLES = {"user_account", "session_token"}


class BackupError(Exception):
    pass


def _plain(value):
    if isinstance(value, datetime | date):
        return value.isoformat()
    return value


def export_json(s: Session) -> dict:
    tables: dict[str, list[dict]] = {}
    for name, table in Base.metadata.tables.items():
        if name in EXCLUDED_TABLES:
            continue
        rows = s.execute(select(table).order_by(*table.primary_key.columns)).mappings().all()
        tables[name] = [{key: _plain(value) for key, value in row.items()} for row in rows]
    return {"schema_version": SCHEMA_VERSION, "tables": tables}


def _defuse(text: str) -> str:
    """Stop spreadsheet apps from running a cell that starts like a formula."""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def export_csv_snapshots(s: Session) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["institution", "account", "currency", "as_of", "amount", "source"])
    query = (
        select(Institution.name, Account.name, BalanceSnapshot)
        .join(Account, Account.id == BalanceSnapshot.account_id)
        .join(Institution, Institution.id == Account.institution_id)
        .order_by(Institution.name, Account.name, BalanceSnapshot.as_of, BalanceSnapshot.id)
    )
    for institution, account, snap in s.execute(query):
        writer.writerow(
            [
                _defuse(institution),
                _defuse(account),
                snap.currency,
                snap.as_of.isoformat(),
                format_amount(snap.amount_minor, snap.currency),
                snap.source,
            ]
        )
    return out.getvalue()


def _key(passphrase: str, salt: bytes, n: int = SCRYPT_N) -> bytes:
    return Scrypt(salt=salt, length=32, n=n, r=8, p=1).derive(passphrase.encode())


def backup_encrypted(db_path: str | Path, out: str | Path, passphrase: str) -> None:
    if len(passphrase) < MIN_PASSPHRASE:
        raise BackupError(f"passphrase must be at least {MIN_PASSPHRASE} characters")
    path = Path(db_path)
    if not path.is_file():
        raise BackupError(f"no database at {path}")
    # Read-only, so a wrong path can never create an empty database; the consistent online copy
    # (safe while the app is writing) goes to memory, so no unencrypted copy ever reaches the disk.
    source = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    copy = sqlite3.connect(":memory:")
    try:
        source.backup(copy)
        plaintext = copy.serialize()
    finally:
        copy.close()
        source.close()
    salt, nonce = os.urandom(SALT_LEN), os.urandom(NONCE_LEN)
    header = MAGIC + bytes([SCRYPT_LOG_N])
    ciphertext = AESGCM(_key(passphrase, salt)).encrypt(nonce, plaintext, header + salt)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    # Write beside the target and rename, so a crash never leaves a half-written backup in place
    # of a good one. mkstemp creates the file readable by its owner only.
    fd, tmp_name = tempfile.mkstemp(dir=out.parent, suffix=".partial")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(header + salt + nonce + ciphertext)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, out)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def restore_encrypted(backup: str | Path, out_db: str | Path, passphrase: str) -> None:
    out_db = Path(out_db)
    if out_db.exists():
        raise BackupError(f"refusing to overwrite {out_db}")
    raw = Path(backup).read_bytes()
    if raw.startswith(MAGIC):
        log_n = raw[len(MAGIC)] if len(raw) > len(MAGIC) else 0
        if not 14 <= log_n <= MAX_LOG_N:
            raise BackupError("not a Njord backup file")
        start = len(MAGIC) + 1
        aad_end = start + SALT_LEN
        aad = raw[:aad_end]
        n = 2**log_n
    elif raw.startswith(MAGIC_V1):
        start = len(MAGIC_V1)
        aad_end = start
        aad = MAGIC_V1
        n = 2**15
    else:
        raise BackupError("not a Njord backup file")
    header = start + SALT_LEN + NONCE_LEN
    if len(raw) <= header:
        raise BackupError("not a Njord backup file")
    salt = raw[start : start + SALT_LEN]
    nonce = raw[start + SALT_LEN : header]
    try:
        plaintext = AESGCM(_key(passphrase, salt, n)).decrypt(nonce, raw[header:], aad)
    except InvalidTag:
        raise BackupError("wrong passphrase or damaged backup") from None
    out_db.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=out_db.parent, suffix=".restore")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(plaintext)
        check = sqlite3.connect(tmp)
        try:
            result = check.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            check.close()
        if result != "ok":
            raise BackupError("restored database failed its integrity check")
        os.replace(tmp, out_db)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
