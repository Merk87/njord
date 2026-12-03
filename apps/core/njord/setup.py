"""First run: create the household and the first sign-in from the browser.

While nobody can sign in, the server makes a one-time setup code when it starts and prints it in its
own output, so only someone who can see the terminal (or `docker compose logs`) can set Njord up.
The code lives in memory: a restart makes a new one, and it is gone once a sign-in exists.
"""

import hmac
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.accounts.people import MAX_PEOPLE, add_person, add_sign_in, check_sign_in, clean_name
from njord.accounts.service import AccountError
from njord.models import AppMeta, User
from njord.money import CURRENCY_EXPONENT

_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I/L to misread
CURRENCY_KEY = "reporting_currency"


class SetupDone(Exception):
    """Someone can already sign in: setup is over."""


def new_setup_code() -> str:
    """Eight characters from 31 (about 40 bits), as two groups of four. With five tries per five
    minutes per address, guessing it would take far longer than any install waits to be set up."""
    raw = "".join(secrets.choice(_ALPHABET) for _ in range(8))
    return f"{raw[:4]}-{raw[4:]}"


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
    currency: str,
) -> User:
    """The household, your sign-in and the reporting currency, all or nothing."""
    if not setup_needed(s):
        raise SetupDone
    check_sign_in(username, password)
    if currency not in CURRENCY_EXPONENT:
        raise AccountError(f"unknown currency: {currency}")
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
    s.merge(AppMeta(key=CURRENCY_KEY, value=currency))
    return add_sign_in(s, members[me].id, username, password)


def stored_currency(s: Session) -> str | None:
    """The reporting currency chosen at setup; it then wins over NJORD_REPORTING_CURRENCY."""
    row = s.get(AppMeta, CURRENCY_KEY)
    return row.value if row else None


def set_reporting_currency(s: Session, currency: str) -> None:
    """The general currency every total is shown in. Nothing stored is rewritten: reports convert
    at the rate of each date, so changing it back gives the same figures as before."""
    if currency not in CURRENCY_EXPONENT:
        raise AccountError(f"unknown currency: {currency}")
    s.merge(AppMeta(key=CURRENCY_KEY, value=currency))
