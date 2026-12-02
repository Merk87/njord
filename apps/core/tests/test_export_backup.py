import csv
import io
import json
import os
import stat
import tempfile
from contextlib import closing
from datetime import date, datetime

import pytest
from sqlalchemy.orm import Session

from njord.accounts.service import create_account, create_institution, create_member
from njord.db import make_engine
from njord.exportbackup import (
    BackupError,
    backup_encrypted,
    export_csv_snapshots,
    export_json,
    restore_encrypted,
)
from njord.ledger.snapshots import add_snapshot, set_fx_rate
from njord.models import SessionToken, User
from njord.money import parse_rate
from njord.reporting.overview import build_overview

PASS = "a long enough passphrase"


@pytest.fixture
def populated(session, engine):
    alex = create_member(session, "Alex")
    sam = create_member(session, "Sam")
    bank = create_institution(session, "Private Bank")
    joint = create_account(
        session,
        institution_id=bank.id,
        name="Joint Savings",
        type="savings",
        currency="GBP",
        owners={alex.id: 5000, sam.id: 5000},
    )
    usd = create_account(
        session,
        institution_id=bank.id,
        name="=SUM(A1)",
        type="investment",
        currency="USD",
        owners={sam.id: 10000},
    )
    add_snapshot(session, joint.id, date(2026, 1, 31), 1_000_101, "manual")
    add_snapshot(session, usd.id, date(2026, 1, 31), -250_00, "csv")
    set_fx_rate(session, date(2026, 1, 1), "USD", "GBP", parse_rate("0.8"), "manual")
    session.add(User(username="alex", password_hash="$argon2id$SECRET", member_id=alex.id))
    session.flush()
    session.add(
        SessionToken(
            user_id=1, token_hash="h" * 64, csrf_token="c", expires_at=datetime(2030, 1, 1)
        )
    )
    session.commit()
    return engine.url.database, [alex.id, sam.id]


def test_json_export_has_the_data_but_no_credentials(session, populated):
    data = export_json(session)
    assert data["schema_version"] == 1
    assert {"account", "balance_snapshot", "fx_rate", "account_owner"} <= set(data["tables"])
    assert "user_account" not in data["tables"] and "session_token" not in data["tables"]
    text = json.dumps(data)
    assert "SECRET" not in text and "password_hash" not in text
    amounts = [row["amount_minor"] for row in data["tables"]["balance_snapshot"]]
    assert sorted(amounts) == [-25_000, 1_000_101] and all(isinstance(a, int) for a in amounts)


def test_csv_export_formats_amounts_and_neutralises_formulas(session, populated):
    rows = list(csv.reader(io.StringIO(export_csv_snapshots(session))))
    assert rows[0] == ["institution", "account", "currency", "as_of", "amount", "source"]
    by_account = {r[1]: r for r in rows[1:]}
    assert by_account["Joint Savings"][4] == "10001.01"
    assert by_account["'=SUM(A1)"][4] == "-250.00"  # negative amount stays numeric, name is defused


def test_backup_roundtrip_reproduces_every_view(session, populated, tmp_path):
    db_path, member_ids = populated
    backup = tmp_path / "njord.njordbak"
    backup_encrypted(db_path, backup, PASS)
    restored = tmp_path / "restored" / "njord.db"
    restore_encrypted(backup, restored, PASS)
    other = Session(make_engine(restored))
    for view in ["household", "joint", *[f"member:{m}" for m in member_ids]]:
        want = build_overview(session, view=view, start=date(2026, 1, 1), end=date(2026, 1, 31))
        got = build_overview(other, view=view, start=date(2026, 1, 1), end=date(2026, 1, 31))
        assert got == want, view
    other.close()


def test_backup_file_is_private_and_contains_no_plaintext(populated, tmp_path):
    db_path, _ = populated
    backup = tmp_path / "b.njordbak"
    backup_encrypted(db_path, backup, PASS)
    raw = backup.read_bytes()
    assert raw.startswith(b"NJORDBAK2")
    assert (
        b"Joint Savings" not in raw and b"Private Bank" not in raw and b"SQLite format" not in raw
    )
    assert stat.S_IMODE(os.stat(backup).st_mode) & 0o077 == 0


def test_wrong_passphrase_and_tampering_are_detected(populated, tmp_path):
    db_path, _ = populated
    backup = tmp_path / "b.njordbak"
    backup_encrypted(db_path, backup, PASS)
    with pytest.raises(BackupError):
        restore_encrypted(backup, tmp_path / "x.db", "another long passphrase")
    raw = bytearray(backup.read_bytes())
    raw[-5] ^= 0xFF
    bad = tmp_path / "bad.njordbak"
    bad.write_bytes(bytes(raw))
    with pytest.raises(BackupError):
        restore_encrypted(bad, tmp_path / "y.db", PASS)
    assert not (tmp_path / "x.db").exists() and not (tmp_path / "y.db").exists()


def test_not_a_backup_and_weak_passphrase_are_refused(populated, tmp_path):
    db_path, _ = populated
    junk = tmp_path / "junk"
    junk.write_bytes(b"hello")
    with pytest.raises(BackupError):
        restore_encrypted(junk, tmp_path / "z.db", PASS)
    with pytest.raises(BackupError):
        backup_encrypted(db_path, tmp_path / "w.njordbak", "short")


def test_restore_never_overwrites_an_existing_file(populated, tmp_path):
    db_path, _ = populated
    backup = tmp_path / "b.njordbak"
    backup_encrypted(db_path, backup, PASS)
    target = tmp_path / "existing.db"
    target.write_bytes(b"precious")
    with pytest.raises(BackupError):
        restore_encrypted(backup, target, PASS)
    assert target.read_bytes() == b"precious"


def test_new_backups_record_a_strong_scrypt_cost_and_old_ones_still_restore(populated, tmp_path):
    import sqlite3

    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    from njord import exportbackup as eb

    db_path, _ = populated
    backup = tmp_path / "b.njordbak"
    backup_encrypted(db_path, backup, PASS)
    assert backup.read_bytes()[len(eb.MAGIC)] >= 17  # OWASP minimum for scrypt (N = 2**17)

    # A format 1 file (fixed N = 2**15, as written by earlier versions) is still read.
    plain = tmp_path / "plain.db"
    with closing(sqlite3.connect(str(db_path))) as src, closing(sqlite3.connect(str(plain))) as dst:
        src.backup(dst)
    salt, nonce = b"s" * 16, b"n" * 12
    old = eb.MAGIC_V1 + salt + nonce
    old += AESGCM(eb._key(PASS, salt, 2**15)).encrypt(nonce, plain.read_bytes(), eb.MAGIC_V1)
    legacy = tmp_path / "old.njordbak"
    legacy.write_bytes(old)
    restore_encrypted(legacy, tmp_path / "old.db", PASS)
    assert (tmp_path / "old.db").exists()


def test_a_tampered_header_or_cost_is_refused_before_any_key_is_derived(populated, tmp_path):
    from njord import exportbackup as eb

    db_path, _ = populated
    backup = tmp_path / "b.njordbak"
    backup_encrypted(db_path, backup, PASS)
    raw = bytearray(backup.read_bytes())
    raw[len(eb.MAGIC)] = 40  # a cost that would need terabytes
    huge = tmp_path / "huge.njordbak"
    huge.write_bytes(bytes(raw))
    with pytest.raises(BackupError):
        restore_encrypted(huge, tmp_path / "h.db", PASS)
    raw[len(eb.MAGIC)] = 16  # a plausible but lowered cost: the header is authenticated
    weak = tmp_path / "weak.njordbak"
    weak.write_bytes(bytes(raw))
    with pytest.raises(BackupError):
        restore_encrypted(weak, tmp_path / "w.db", PASS)


def test_overwriting_a_backup_keeps_it_private_and_leaves_no_partial_file(populated, tmp_path):
    db_path, _ = populated
    backup = tmp_path / "b.njordbak"
    backup.write_bytes(b"old")
    os.chmod(backup, 0o644)
    backup_encrypted(db_path, backup, PASS)
    assert stat.S_IMODE(os.stat(backup).st_mode) == 0o600
    assert [p.name for p in tmp_path.iterdir() if p.name.endswith(".partial")] == []


def test_backing_up_a_database_that_is_not_there_fails_and_creates_nothing(tmp_path):
    missing = tmp_path / "missing.db"
    out = tmp_path / "backup.njordbak"
    with pytest.raises(BackupError, match="no database"):
        backup_encrypted(missing, out, PASS)
    assert not missing.exists()
    assert not out.exists()


def test_the_copy_being_encrypted_never_touches_the_disk(populated, tmp_path, monkeypatch):
    made: list[str] = []
    real = tempfile.mkstemp

    def watched(*args, **kwargs):
        fd, name = real(*args, **kwargs)
        made.append(name)
        return fd, name

    monkeypatch.setattr(tempfile, "mkstemp", watched)
    db_path, _ = populated
    backup_encrypted(db_path, tmp_path / "b.njordbak", PASS)
    assert all(name.endswith(".partial") for name in made)  # only the encrypted output's temp file
