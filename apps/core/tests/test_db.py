from pathlib import Path

from sqlalchemy import text

from njord.config import Settings
from njord.db import make_engine, session_scope


def test_engine_enables_wal_and_foreign_keys(tmp_path: Path):
    engine = make_engine(tmp_path / "t.db")
    with engine.connect() as conn:
        assert conn.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1


def test_settings_read_the_env_file_at_the_repository_root_wherever_the_command_runs(
    monkeypatch, tmp_path: Path
):
    from njord import config

    assert config.ENV_FILE == config.REPO_ROOT / ".env"
    monkeypatch.setitem(Settings.model_config, "env_file", config.ENV_FILE)  # undo the isolation
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("NJORD_REPORTING_CURRENCY=EUR\n")
    assert Settings().reporting_currency != "EUR"  # a .env in the working directory is not read


def test_settings_reads_db_path_from_environment(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("NJORD_DB_PATH", str(tmp_path / "x.db"))
    assert Settings().db_path == tmp_path / "x.db"


def test_session_scope_commits_on_success_and_rolls_back_on_error(tmp_path: Path):
    engine = make_engine(tmp_path / "t.db")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE t (v INTEGER)"))
    with session_scope(engine) as s:
        s.execute(text("INSERT INTO t VALUES (1)"))
    try:
        with session_scope(engine) as s:
            s.execute(text("INSERT INTO t VALUES (2)"))
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    with engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM t")).scalar() == 1


def test_a_relative_database_path_is_anchored_to_the_repository_not_the_working_directory(
    monkeypatch, tmp_path: Path
):
    from njord.config import REPO_ROOT, Settings

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("NJORD_DB_PATH", raising=False)
    assert Settings(_env_file=None).db_path == REPO_ROOT / "data" / "njord.db"
    monkeypatch.setenv("NJORD_DB_PATH", "other/x.db")
    assert Settings(_env_file=None).db_path == REPO_ROOT / "other" / "x.db"
    monkeypatch.setenv("NJORD_DB_PATH", str(tmp_path / "abs.db"))
    assert Settings(_env_file=None).db_path == tmp_path / "abs.db"


def test_a_savepoint_released_first_does_not_commit_what_a_later_rollback_should_undo(
    tmp_path: Path,
):
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session

    from njord.models import Base, HouseholdMember

    engine = make_engine(tmp_path / "sp.db")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        with s.begin_nested():  # no write has happened yet in this transaction
            s.add(HouseholdMember(name="Ann"))
        s.rollback()
    with Session(engine) as s:
        assert s.scalar(select(func.count()).select_from(HouseholdMember)) == 0
