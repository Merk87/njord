"""Scheduled flows: recurring amounts in or out, possibly in no account (for example rent)."""

import re
from calendar import monthrange
from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from njord.accounts.service import AccountError
from njord.accounts.types import ACCOUNT_TYPES
from njord.ledger.snapshots import NotFound
from njord.models import Account, FlowEntry, FlowOwner, HouseholdMember, ScheduledFlow
from njord.money import BASIS_POINTS, CURRENCY_EXPONENT, div_half_even

FREQUENCY_MONTHS = {"monthly": 1, "quarterly": 3, "annual": 12}


class FlowError(AccountError):
    pass


_PERIOD = re.compile(r"^(\d{4})-(\d{2})$")


def _index(period: str) -> int:
    match = _PERIOD.match(period)
    if match is None or not (1990 <= int(match[1]) <= 2200 and 1 <= int(match[2]) <= 12):
        raise FlowError(f"not a valid month (use YYYY-MM): {period!r}")
    return int(match[1]) * 12 + int(match[2]) - 1


def period_of(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def occurrences(flow: ScheduledFlow, first: str, last: str) -> list[tuple[str, date]]:
    """Planned occurrences of a flow whose month lies in [first, last] (YYYY-MM, inclusive)."""
    step = FREQUENCY_MONTHS[flow.frequency]
    start_index = flow.start_date.year * 12 + flow.start_date.month - 1
    result: list[tuple[str, date]] = []
    for index in range(max(_index(first), start_index), _index(last) + 1):
        if (index - start_index) % step:
            continue
        year, month = divmod(index, 12)
        on = date(year, month + 1, min(flow.day, monthrange(year, month + 1)[1]))
        if on < flow.start_date or (flow.end_date is not None and on > flow.end_date):
            continue
        result.append((f"{year:04d}-{month + 1:02d}", on))
    return result


def monthly_equivalent(flow: ScheduledFlow) -> int:
    return div_half_even(flow.amount_minor, FREQUENCY_MONTHS[flow.frequency])


def create_flow(
    s: Session,
    *,
    name: str,
    direction: str,
    amount_minor: int,
    currency: str,
    frequency: str,
    day: int,
    start_date: date,
    end_date: date | None,
    account_id: int | None,
    owners: dict[int, int] | None,
) -> ScheduledFlow:
    if not name.strip():
        raise FlowError("a flow needs a name")
    if direction not in ("in", "out"):
        raise FlowError("direction must be 'in' or 'out'")
    if frequency not in FREQUENCY_MONTHS:
        raise FlowError("frequency must be monthly, quarterly or annual")
    if amount_minor <= 0:
        raise FlowError("the amount must be greater than zero")
    if not 1 <= day <= 28:
        raise FlowError("the day of the month must be between 1 and 28")
    if currency not in CURRENCY_EXPONENT:
        raise FlowError(f"unknown currency: {currency!r}")
    if end_date is not None and end_date < start_date:
        raise FlowError("the end date is before the start date")
    if account_id is not None:
        account = s.get(Account, account_id)
        if account is None:
            raise FlowError("unknown account")
        if ACCOUNT_TYPES[account.type].kind != "asset":
            raise FlowError("attach flows to asset accounts (mortgages have their own schedule)")
        if account.currency != currency:
            raise FlowError(f"the flow is in {currency} but the account is in {account.currency}")
        owners = None
    else:
        if not owners:
            raise FlowError("money that appears in no account needs owner shares")
        if any(share <= 0 for share in owners.values()) or sum(owners.values()) != BASIS_POINTS:
            raise FlowError("shares must total 10000 basis points (100%)")
        known = set(s.scalars(select(HouseholdMember.id).where(HouseholdMember.id.in_(owners))))
        if known != set(owners):
            raise FlowError("unknown household member")
    flow = ScheduledFlow(
        name=name.strip(),
        direction=direction,
        amount_minor=amount_minor,
        currency=currency,
        frequency=frequency,
        day=day,
        start_date=start_date,
        end_date=end_date,
        account_id=account_id,
    )
    s.add(flow)
    s.flush()
    for member_id, share in (owners or {}).items():
        s.add(FlowOwner(flow_id=flow.id, member_id=member_id, share_bp=share))
    s.flush()
    return flow


def delete_flow(s: Session, flow_id: int) -> None:
    flow = s.get(ScheduledFlow, flow_id)
    if flow is None:
        raise NotFound("no such flow")
    s.execute(delete(FlowOwner).where(FlowOwner.flow_id == flow_id))
    s.execute(delete(FlowEntry).where(FlowEntry.flow_id == flow_id))
    s.delete(flow)
    s.flush()


def set_entry(s: Session, flow_id: int, period: str, amount_minor: int) -> FlowEntry:
    _index(period)
    if s.get(ScheduledFlow, flow_id) is None:
        raise NotFound("no such flow")
    if amount_minor < 0:
        raise FlowError("the amount cannot be negative")
    row = s.scalar(
        select(FlowEntry).where(FlowEntry.flow_id == flow_id, FlowEntry.period == period)
    )
    if row is None:
        row = FlowEntry(flow_id=flow_id, period=period, amount_minor=amount_minor)
        s.add(row)
    else:
        row.amount_minor = amount_minor
    s.flush()
    return row


def delete_entry(s: Session, flow_id: int, period: str) -> None:
    _index(period)
    row = s.scalar(
        select(FlowEntry).where(FlowEntry.flow_id == flow_id, FlowEntry.period == period)
    )
    if row is None:
        raise NotFound("no such entry")
    s.delete(row)
    s.flush()


def all_flows(s: Session) -> list[ScheduledFlow]:
    return list(s.scalars(select(ScheduledFlow).order_by(ScheduledFlow.name, ScheduledFlow.id)))
