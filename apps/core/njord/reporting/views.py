"""Whose money a report counts. The same view strings everywhere:

  household    every account once, at full value
  joint        accounts with two or more owners, at full value
  member:<id>  that member's share of each account they own (largest-remainder allocation by the
               account's owner shares, so the member views always add up to the household)

`ViewShares` applies a view to single amounts (a transaction, a balance) of an account.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.models import AccountOwner, HouseholdMember
from njord.money import allocate

HOUSEHOLD = "household"
JOINT = "joint"


class UnknownView(ValueError):
    pass


def parse_view(s: Session, view: str) -> int | None:
    """The member id of a `member:<id>` view, None for household and joint. Anything else, or a
    member that does not exist, is an UnknownView."""
    if view in (HOUSEHOLD, JOINT):
        return None
    prefix, _, raw = view.partition(":")
    if prefix != "member" or not raw.isdigit():
        raise UnknownView(f"unknown view: {view!r}")
    member = s.get(HouseholdMember, int(raw))
    if member is None:
        raise UnknownView(f"unknown member: {raw}")
    return member.id


class ViewShares:
    """The part of an account's amounts that a view counts."""

    def __init__(self, s: Session, view: str = HOUSEHOLD):
        self.view = view
        self.member_id = parse_view(s, view)
        owners: dict[int, list[tuple[int, int]]] = {}
        for row in s.scalars(
            select(AccountOwner).order_by(AccountOwner.account_id, AccountOwner.member_id)
        ):
            owners.setdefault(row.account_id, []).append((row.member_id, row.share_bp))
        self.owners = owners

    @property
    def is_household(self) -> bool:
        return self.view == HOUSEHOLD

    def includes(self, account_id: int) -> bool:
        owners = self.owners.get(account_id, [])
        if self.view == HOUSEHOLD:
            return True
        if self.view == JOINT:
            return len(owners) > 1
        return any(member == self.member_id for member, _ in owners)

    def share(self, account_id: int, amount: int) -> int | None:
        """The view's part of `amount`, or None when the account is not in the view. A member's
        part is split from the size of the amount and keeps its sign, so a payment and a refund of
        the same size split the same way."""
        if not self.includes(account_id):
            return None
        if self.member_id is None:
            return amount
        owners = self.owners[account_id]
        index = next(i for i, (member, _) in enumerate(owners) if member == self.member_id)
        part = allocate(abs(amount), [share for _, share in owners])[index]
        return -part if amount < 0 else part
