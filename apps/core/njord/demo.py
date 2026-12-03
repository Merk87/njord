"""The backend for recording the public demo: the synthetic household, served on this machine only.

`scripts/build_demo.sh` starts it, the dashboard's crawl asks it everything a visitor can see, and
the answers become the static demo. Nothing here touches the owner's database or the network.
"""

from datetime import date
from pathlib import Path

from fastapi import FastAPI
from sqlalchemy import select

from njord.api.app import create_app
from njord.cli import upgrade_schema
from njord.config import Settings
from njord.db import make_engine, session_scope
from njord.markets.prices import MarketError
from njord.models import HouseholdMember, User
from njord.security.passwords import hash_password
from njord.seed import seed_demo

REPOSITORY = Path(__file__).resolve().parents[3]
USERNAME = "alex"  # what setup makes for Alex: the name in lower case


class DemoRefused(Exception):
    """The demo database or its day is not one the demo may use."""


def prepare_demo_db(path: Path, today: date, password: str) -> None:
    """A new database outside the repository with the demo household and a `demo` sign-in."""
    path = path.resolve()
    if path.is_relative_to(REPOSITORY):
        raise DemoRefused("the demo database lives outside the repository (use a temporary folder)")
    if path.exists():
        raise DemoRefused(f"{path} already exists: the demo always starts from a new database")
    upgrade_schema(path)
    engine = make_engine(path)
    try:
        with session_scope(engine) as s:
            seed_demo(s, today)
            first = s.scalars(select(HouseholdMember).order_by(HouseholdMember.id)).first()
            s.add(
                User(username=USERNAME, password_hash=hash_password(password), member_id=first.id)
            )
    finally:
        engine.dispose()


def _no_network(_url: str) -> str:
    raise MarketError("the demo never fetches prices")


def demo_app(path: Path, today: date) -> FastAPI:
    """The API over the demo database. The backend reads the real date, so it must be `today`."""
    if date.today() != today:
        raise DemoRefused(f"the demo is recorded for {today} but today is {date.today()}")
    settings = Settings(
        _env_file=None,  # the owner's .env never shapes the demo
        db_path=path,
        allowed_hosts=["127.0.0.1", "localhost", "testserver"],
        fx_auto_fetch=False,
        static_dir=None,
    )
    return create_app(
        settings=settings,
        fx_get=lambda _url: '{"rates": {}}',
        market_get=_no_network,
    )
