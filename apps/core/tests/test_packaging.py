"""What the installed package carries: the desktop app installs Njord as a wheel, outside this
repository, so everything init-db needs must be inside the `njord` package."""

import tomllib
from fnmatch import fnmatch
from pathlib import Path

from sqlalchemy import inspect

import njord
from njord.cli import MIGRATIONS, upgrade_schema
from njord.db import engine_at
from njord.models import Base

PACKAGE = Path(njord.__file__).parent
PYPROJECT = PACKAGE.parent / "pyproject.toml"


def test_the_migrations_live_inside_the_package():
    assert MIGRATIONS == PACKAGE / "migrations"
    assert (MIGRATIONS / "env.py").is_file()
    assert any((MIGRATIONS / "versions").glob("0001_*.py"))


def test_the_wheel_carries_every_migration_file():
    patterns = tomllib.loads(PYPROJECT.read_text())["tool"]["setuptools"]["package-data"]["njord"]
    files = [
        p.relative_to(PACKAGE).as_posix()
        for p in (PACKAGE / "migrations").rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    ]
    assert files
    for f in files:
        assert any(fnmatch(f, pattern) for pattern in patterns), f


def test_init_db_builds_a_new_database_from_the_package_alone(tmp_path):
    db = tmp_path / "fresh.db"
    upgrade_schema(db)
    with engine_at(db) as engine:
        tables = set(inspect(engine).get_table_names())
    assert tables == set(Base.metadata.tables) | {"alembic_version"}
