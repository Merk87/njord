"""The people in the household and their sign-ins: any number of people, no administrator.

Everyone signed in is equal: they can add people, give a person a sign-in and remove someone
else's. A person who owns something, or can sign in, stays until that is moved or removed.
"""

import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from njord.accounts.service import AccountError
from njord.models import AccountOwner, FlowOwner, HouseholdMember, SessionToken, User
from njord.security.passwords import hash_password

MIN_PASSWORD = 12
MAX_PASSWORD = 500
MAX_PEOPLE = 50
MAX_NAME = 60
_USERNAME = re.compile(r"[A-Za-z0-9._-]{3,100}")


class PersonInUse(AccountError):
    """A person who still owns something or can sign in cannot be removed."""


def clean_name(name: str) -> str:
    cleaned = " ".join(name.split())
    if not cleaned:
        raise AccountError("a person needs a name")
    if len(cleaned) > MAX_NAME:
        raise AccountError(f"a name has at most {MAX_NAME} characters")
    return cleaned


def check_sign_in(username: str, password: str) -> None:
    if not _USERNAME.fullmatch(username):
        raise AccountError(
            "a username is 3 to 100 letters, digits, dots, dashes or underscores, without spaces"
        )
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise AccountError(f"a password has at least {MIN_PASSWORD} characters")


def _name_taken(s: Session, name: str, other_than: int | None = None) -> bool:
    query = select(HouseholdMember.id).where(func.lower(HouseholdMember.name) == name.lower())
    if other_than is not None:
        query = query.where(HouseholdMember.id != other_than)
    return s.scalar(query) is not None


def add_person(s: Session, name: str) -> HouseholdMember:
    name = clean_name(name)
    if _name_taken(s, name):
        raise AccountError(f"{name} is already in the household")
    if s.scalar(select(func.count(HouseholdMember.id))) >= MAX_PEOPLE:
        raise AccountError(f"a household has at most {MAX_PEOPLE} people")
    member = HouseholdMember(name=name)
    s.add(member)
    s.flush()
    return member


def rename_person(s: Session, member_id: int, name: str) -> HouseholdMember:
    member = s.get(HouseholdMember, member_id)
    if member is None:
        raise AccountError("no such person")
    name = clean_name(name)
    if _name_taken(s, name, other_than=member_id):
        raise AccountError(f"{name} is already in the household")
    member.name = name
    s.flush()
    return member


def remove_person(s: Session, member_id: int) -> None:
    member = s.get(HouseholdMember, member_id)
    if member is None:
        raise AccountError("no such person")
    if s.scalar(select(AccountOwner.member_id).where(AccountOwner.member_id == member_id).limit(1)):
        raise PersonInUse(f"{member.name} owns accounts: give them to someone else first")
    if s.scalar(select(FlowOwner.member_id).where(FlowOwner.member_id == member_id).limit(1)):
        raise PersonInUse(f"{member.name} has scheduled money: change or remove it first")
    if s.scalar(select(User.id).where(User.member_id == member_id).limit(1)):
        raise PersonInUse(f"{member.name} can sign in: remove their sign-in first")
    s.delete(member)
    s.flush()


def add_sign_in(s: Session, member_id: int, username: str, password: str) -> User:
    check_sign_in(username, password)
    if s.get(HouseholdMember, member_id) is None:
        raise AccountError("no such person")
    username = username.lower()  # sign-in ignores case, so usernames are kept in lowercase
    if s.scalar(select(User.id).where(func.lower(User.username) == username)):
        raise AccountError("that username is taken")
    user = User(username=username, password_hash=hash_password(password), member_id=member_id)
    s.add(user)
    s.flush()
    return user


def remove_sign_in(s: Session, user_id: int, current_user_id: int) -> None:
    if user_id == current_user_id:
        raise AccountError("you cannot remove your own sign-in")
    user = s.get(User, user_id)
    if user is None:
        raise AccountError("no such sign-in")
    for token in s.scalars(select(SessionToken).where(SessionToken.user_id == user_id)):
        s.delete(token)
    s.delete(user)
    s.flush()


def set_password(s: Session, user_id: int, password: str, by_user_id: int) -> None:
    """Someone else's new password (they lost theirs). Every session of theirs ends."""
    if user_id == by_user_id:
        raise AccountError("change your own password in Sign-in and security, with the current one")
    user = s.get(User, user_id)
    if user is None:
        raise AccountError("no such sign-in")
    check_sign_in(user.username, password)
    user.password_hash = hash_password(password)
    for token in s.scalars(select(SessionToken).where(SessionToken.user_id == user_id)):
        s.delete(token)
    s.flush()


def reset_password_on_this_computer(s: Session, user_id: int, password: str) -> None:
    """A new password set from the desktop app's own window, for someone who lost theirs while
    nobody else can sign in. Same rules as any password; every session of theirs ends."""
    user = s.get(User, user_id)
    if user is None:
        raise AccountError("no such sign-in")
    check_sign_in(user.username, password)
    user.password_hash = hash_password(password)
    for token in s.scalars(select(SessionToken).where(SessionToken.user_id == user_id)):
        s.delete(token)
    s.flush()


def list_people(s: Session) -> list[dict]:
    """Everyone, in order, with their sign-in and how much they own (for Settings)."""
    users = {u.member_id: u for u in s.scalars(select(User).order_by(User.id))}
    accounts = dict(
        s.execute(
            select(AccountOwner.member_id, func.count(AccountOwner.account_id)).group_by(
                AccountOwner.member_id
            )
        ).all()
    )
    flows = dict(
        s.execute(
            select(FlowOwner.member_id, func.count(FlowOwner.flow_id)).group_by(FlowOwner.member_id)
        ).all()
    )
    return [
        {
            "id": m.id,
            "name": m.name,
            "sign_in": (
                {"id": users[m.id].id, "username": users[m.id].username} if m.id in users else None
            ),
            "accounts": accounts.get(m.id, 0),
            "flows": flows.get(m.id, 0),
        }
        for m in s.scalars(select(HouseholdMember).order_by(HouseholdMember.id))
    ]
