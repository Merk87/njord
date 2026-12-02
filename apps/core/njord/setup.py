"""First run: create the household and the first sign-in from the browser.

While nobody can sign in, the server makes a one-time setup code when it starts and prints it in its
own output, so only someone who can see the terminal (or `docker compose logs`) can set Njord up.
The code lives in memory: a restart makes a new one, and it is gone once a sign-in exists.
"""

import hmac
import secrets
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.accounts.people import MAX_PEOPLE, add_person, add_sign_in, check_sign_in, clean_name
from njord.accounts.service import AccountError
from njord.models import Account, HouseholdMember, User
from njord.seed import seed_demo

_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I/L to misread


class SetupDone(Exception):
    """Someone can already sign in: setup is over."""


def new_setup_code() -> str:
    """Twelve characters from 31 (about 59 bits) in three groups of four."""
    raw = "".join(secrets.choice(_ALPHABET) for _ in range(12))
    return f"{raw[:4]}-{raw[4:8]}-{raw[8:]}"


def _normal(code: str) -> str:
    return "".join(ch for ch in code.upper() if ch.isalnum())


def code_matches(expected: str | None, given: str) -> bool:
    if not expected:
        return False
    return hmac.compare_digest(_normal(expected).encode(), _normal(given).encode())


def setup_needed(s: Session) -> bool:
    return s.scalar(select(User.id).limit(1)) is None


def complete_setup(
    s: Session,
    *,
    people: list[str],
    me: int,
    username: str,
    password: str,
    demo: bool = False,
    today: date | None = None,
) -> User:
    """The household (or the demo one) and your sign-in, all or nothing."""
    if not setup_needed(s):
        raise SetupDone
    check_sign_in(username, password)
    if demo:
        if s.scalar(select(Account.id).limit(1)) is not None:
            raise AccountError("the demo household needs an empty Njord")
        seed_demo(s, today or date.today())
        member = s.scalars(select(HouseholdMember).order_by(HouseholdMember.id)).first()
    else:
        if not people:
            raise AccountError("add at least one person")
        if len(people) > MAX_PEOPLE:
            raise AccountError(f"a household has at most {MAX_PEOPLE} people")
        names = [clean_name(p) for p in people]
        if len({n.lower() for n in names}) != len(names):
            raise AccountError("each person needs a different name")
        if not 0 <= me < len(names):
            raise AccountError("choose which person you are")
        members = [add_person(s, n) for n in names]
        member = members[me]
    return add_sign_in(s, member.id, username, password)
