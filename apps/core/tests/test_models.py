from datetime import date
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from njord.cli import MIGRATIONS
from njord.db import engine_at
from njord.models import (
    Account,
    AccountOwner,
    BalanceSnapshot,
    Base,
    FxRate,
    HouseholdMember,
    Institution,
)


def _account(session) -> Account:
    member = HouseholdMember(name="Alex")
    inst = Institution(name="Bank")
    session.add_all([member, inst])
    session.flush()
    acc = Account(institution_id=inst.id, name="Current", type="current", currency="GBP")
    session.add(acc)
    session.flush()
    session.add(AccountOwner(account_id=acc.id, member_id=member.id, share_bp=10000))
    session.commit()
    return acc


def test_snapshot_is_unique_per_account_date_source(session):
    acc = _account(session)
    session.add(
        BalanceSnapshot(
            account_id=acc.id,
            as_of=date(2026, 1, 31),
            amount_minor=100,
            currency="GBP",
            source="manual",
        )
    )
    session.commit()
    session.add(
        BalanceSnapshot(
            account_id=acc.id,
            as_of=date(2026, 1, 31),
            amount_minor=200,
            currency="GBP",
            source="manual",
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()


def test_account_with_snapshots_cannot_be_deleted(session):
    acc = _account(session)
    session.add(
        BalanceSnapshot(
            account_id=acc.id,
            as_of=date(2026, 1, 31),
            amount_minor=100,
            currency="GBP",
            source="manual",
        )
    )
    session.commit()
    session.delete(acc)
    with pytest.raises(IntegrityError):
        session.commit()


def test_share_must_be_between_1_and_10000(session):
    acc = _account(session)
    other = HouseholdMember(name="Sam")
    session.add(other)
    session.flush()
    session.add(AccountOwner(account_id=acc.id, member_id=other.id, share_bp=0))
    with pytest.raises(IntegrityError):
        session.commit()


def test_fx_rate_must_be_positive(session):
    session.add(FxRate(as_of=date(2026, 1, 1), base="USD", quote="GBP", rate_scaled=0, source="m"))
    with pytest.raises(IntegrityError):
        session.commit()


def _alembic_config(db_path: Path) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    return cfg


def test_migrations_create_every_table_and_match_the_models(tmp_path):
    db = tmp_path / "mig.db"
    cfg = _alembic_config(db)
    command.upgrade(cfg, "head")
    with engine_at(db) as engine:
        tables = set(inspect(engine).get_table_names())
    expected = set(Base.metadata.tables) | {"alembic_version"}
    assert tables == expected
    command.check(cfg)  # raises if models.py and migrations drift


def test_migration_0016_never_reuses_an_import_format_id(tmp_path):
    """A deleted format's id is never given to another bank's: batches name formats by id."""
    from sqlalchemy import text

    db = tmp_path / "ids.db"
    command.upgrade(_alembic_config(db), "head")
    insert = text(
        "INSERT INTO import_format (bank, header_key, header, mapping, created_at)"
        " VALUES (:bank, 'k', '[]', '{}', '2026-12-08')"
    )
    with engine_at(db) as engine, engine.begin() as c:
        first = c.execute(insert, {"bank": "Harbour"}).lastrowid
        c.execute(text("DELETE FROM import_format"))
        second = c.execute(insert, {"bank": "Kite"}).lastrowid
    assert second != first


def test_migration_0016_gives_existing_batches_their_account(tmp_path):
    from sqlalchemy import text

    db = tmp_path / "mig16.db"
    cfg = _alembic_config(db)
    command.upgrade(cfg, "0015")
    with engine_at(db) as engine, engine.begin() as c:
        c.execute(text("INSERT INTO institution (id, name) VALUES (1, 'Bank')"))
        for i in (1, 2, 3):
            c.execute(
                text(
                    "INSERT INTO account (id, institution_id, name, type, currency, status,"
                    " metadata_json) VALUES (:i, 1, :n, 'current', 'GBP', 'active', '{}')"
                ),
                {"i": i, "n": f"A{i}"},
            )
        for i, parser in ((1, "tx_csv/1"), (2, "snapshot_csv/1"), (3, "snapshot_csv/1")):
            c.execute(
                text(
                    "INSERT INTO import_batch (id, file_sha256, parser, status, row_count,"
                    " created_at) VALUES (:i, :h, :p, 'committed', 1, '2026-01-01')"
                ),
                {"i": i, "h": str(i) * 64, "p": parser},
            )
        c.execute(
            text(
                "INSERT INTO bank_transaction (account_id, posted_on, amount_minor, currency,"
                " description, rule_applied, excluded, row_key, import_batch_id)"
                " VALUES (2, '2026-01-01', 1, 'GBP', '', 0, 0, 'k', 1)"
            )
        )
        # Batch 2 holds balances of one account; batch 3 of two accounts.
        for batch, account, day in ((2, 1, 1), (3, 1, 2), (3, 3, 3)):
            c.execute(
                text(
                    "INSERT INTO balance_snapshot (account_id, as_of, amount_minor, currency,"
                    " source, import_batch_id) VALUES (:a, :d, 1, 'GBP', 'csv', :b)"
                ),
                {"a": account, "d": f"2026-01-0{day}", "b": batch},
            )
    command.upgrade(cfg, "head")
    with engine_at(db) as engine, engine.connect() as c:
        got = c.execute(
            text(
                "SELECT id, account_id, file_name, undone_at, ref_set, file_ref"
                " FROM import_batch ORDER BY id"
            )
        ).all()
    assert got == [
        (1, 2, None, None, None, None),
        (2, 1, None, None, None, None),
        (3, None, None, None, None, None),
    ]
    command.downgrade(cfg, "0015")  # what can go does; upgrading again still works
    command.upgrade(cfg, "head")


def test_migration_0016_is_fast_on_a_large_database_and_keeps_remembered_accounts(tmp_path):
    import time

    from sqlalchemy import text

    db = tmp_path / "big.db"
    cfg = _alembic_config(db)
    command.upgrade(cfg, "0015")
    batches, per_batch = 4000, 12
    with engine_at(db) as engine, engine.begin() as c:
        c.execute(text("INSERT INTO institution (id, name) VALUES (1, 'Bank')"))
        c.execute(
            text(
                "INSERT INTO account (id, institution_id, name, type, currency, status,"
                " metadata_json) VALUES (1, 1, 'A', 'current', 'GBP', 'active', '{}')"
            )
        )
        c.execute(
            text(
                "INSERT INTO import_batch (id, file_sha256, parser, status, row_count, created_at)"
                " VALUES (:i, :h, 'tx_csv/1', 'committed', :n, '2026-01-01')"
            ),
            [{"i": i, "h": f"{i:064d}", "n": per_batch} for i in range(1, batches + 1)],
        )
        c.execute(
            text(
                "INSERT INTO bank_transaction (account_id, posted_on, amount_minor, currency,"
                " description, rule_applied, excluded, row_key, import_batch_id)"
                " VALUES (1, '2026-01-01', 1, 'GBP', '', 0, 0, :k, :b)"
            ),
            [{"k": f"{b}-{n}", "b": b} for b in range(1, batches + 1) for n in range(per_batch)],
        )
    started = time.monotonic()
    command.upgrade(cfg, "head")
    assert time.monotonic() - started < 1.5
    with engine_at(db) as engine, engine.begin() as c:
        assert (
            c.execute(text("SELECT COUNT(*) FROM import_batch WHERE account_id = 1")).scalar()
            == batches
        )
        # An undone batch has no rows left: its remembered account survives a downgrade and a
        # new upgrade (which never rewrites an account that is already set).
        c.execute(text("DELETE FROM bank_transaction WHERE import_batch_id = 7"))
        c.execute(text("UPDATE import_batch SET status = 'undone' WHERE id = 7"))
    command.downgrade(cfg, "0015")
    command.upgrade(cfg, "head")
    with engine_at(db) as engine, engine.connect() as c:
        got = c.execute(text("SELECT status, account_id FROM import_batch WHERE id = 7")).one()
        assert tuple(got) == ("undone", 1)
        leftover = c.execute(text("SELECT name FROM sqlite_master WHERE name LIKE 'tmp_%'")).all()
        assert leftover == []
