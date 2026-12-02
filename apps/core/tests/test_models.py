from datetime import date
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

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

CORE = Path(__file__).resolve().parents[1]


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
    cfg = Config(str(CORE / "alembic.ini"))
    cfg.set_main_option("script_location", str(CORE / "migrations"))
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
