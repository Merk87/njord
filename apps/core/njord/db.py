from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session


def make_engine(db_path: Path) -> Engine:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        f"sqlite:///{db_path}",
        hide_parameters=True,  # errors and logs must not echo amounts or descriptions
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _record):  # pragma: no cover - exercised via tests
        # Take over transaction control from pysqlite: by default it only starts a transaction
        # before a write, so a SAVEPOINT issued first starts one and releasing it COMMITS.
        dbapi_conn.isolation_level = None
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        # The fx/price thread and web requests share the file: wait for a writer, don't fail.
        cur.execute("PRAGMA busy_timeout=15000")
        cur.close()

    @event.listens_for(engine, "begin")
    def _begin(conn):  # pragma: no cover - exercised via tests
        conn.exec_driver_sql("BEGIN")

    return engine


@contextmanager
def engine_at(db_path: Path) -> Iterator[Engine]:
    """An engine for one job, with its connections closed when the job is done."""
    engine = make_engine(db_path)
    try:
        yield engine
    finally:
        engine.dispose()


@contextmanager
def session_scope(engine: Engine) -> Iterator[Session]:
    session = Session(engine, expire_on_commit=False)
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
