"""Every number on the dashboard comes from here. Integers only (minor units of the
reporting currency). The frontend formats; it never recomputes.

Views:
  household    every account once, at full value
  joint        accounts with two or more owners, at full value
  member:<id>  that member's share of each account (largest-remainder allocation, so the
               member views always sum exactly to the household figures)
"""

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.accounts.types import ACCOUNT_TYPES, effective_liquid
from njord.ledger.snapshots import balance_as_of, fx_rate_as_of
from njord.models import (
    Account,
    AccountOwner,
    AppMeta,
    BalanceSnapshot,
    Institution,
)
from njord.money import allocate, convert, div_half_even
from njord.reporting.views import UnknownView as UnknownView  # where callers have found it
from njord.reporting.views import parse_view

STALE_DAYS = 45


@dataclass(frozen=True)
class Kpis:
    net_worth: int
    assets: int
    liabilities: int
    liquid_net_worth: int
    change_vs_previous_month: int | None
    # Net worth now against the same point twelve months earlier; None when that is unknown.
    change_vs_12_months_ago: int | None = None


@dataclass(frozen=True)
class SeriesPoint:
    date: date
    assets: int
    liabilities: int
    net_worth: int
    estimated: bool = False  # a counted balance on this date is a reconstructed estimate
    partial: bool = False  # some account that should have a balance does not yet
    estimated_bp: int = (
        0  # share of the value counted that day that is reconstructed (basis points)
    )


@dataclass(frozen=True)
class AllocationItem:
    type: str
    kind: str
    amount: int


@dataclass(frozen=True)
class TypeChange:
    type: str
    kind: str
    # The type's total now minus at the previous month's point (a debt's balance: a rise is more
    # owed); None when that point is missing accounts, like change_vs_previous_month.
    change_minor: int | None


@dataclass(frozen=True)
class LiquiditySplit:
    liquid: int
    illiquid: int


@dataclass(frozen=True)
class ExposureItem:
    currency: str
    amount_gbp: int


@dataclass(frozen=True)
class AccountRow:
    account_id: int
    name: str
    institution: str
    type: str
    kind: str
    currency: str
    native_balance: int | None
    gbp_balance: int | None
    last_as_of: date | None
    stale: bool
    sparkline: list[int | None]
    liquid: bool
    estimated_months: int = 0  # dates in the range on which its value was a reconstruction
    change_minor: int | None = None  # balance now minus at the previous month's point


@dataclass(frozen=True)
class Warning:
    code: str  # "missing_fx" | "no_snapshot" | "stale"
    account_id: int
    detail: str


@dataclass(frozen=True)
class Overview:
    is_demo: bool
    view: str
    as_of: date
    reporting_currency: str
    kpis: Kpis
    series: list[SeriesPoint]
    allocation: list[AllocationItem]
    liquidity: LiquiditySplit
    currency_exposure: list[ExposureItem]
    accounts: list[AccountRow]
    warnings: list[Warning] = field(default_factory=list)
    changes_by_type: list[TypeChange] = field(default_factory=list)


@dataclass(frozen=True)
class _Value:
    counted: bool
    native: int | None
    reporting: int | None
    last_as_of: date | None
    missing_fx: bool
    estimated: bool = False


@dataclass
class _Totals:
    assets: int = 0
    liabilities: int = 0
    liquid_net: int = 0
    counted: int = 0
    expected: int = 0
    estimated: bool = False
    gross: int = 0  # every counted amount, ignoring its sign
    estimated_gross: int = 0  # the part of it that is reconstructed
    by_type: dict[str, int] = field(default_factory=dict)
    by_currency: dict[str, int] = field(default_factory=dict)


def _month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def _series_dates(start: date, end: date) -> list[date]:
    dates = {start, end}
    year, month = start.year, start.month
    while True:
        last = _month_end(year, month)
        if last > end:
            break
        if last >= start:
            dates.add(last)
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return sorted(dates)


def _previous_month_point(end: date, months: int = 1) -> date:
    """The same day `months` earlier; the month end when `end` is a month end."""
    index = end.year * 12 + end.month - 1 - months
    year, month = index // 12, index % 12 + 1
    last = _month_end(year, month)
    if end == _month_end(end.year, end.month):
        return last
    return date(year, month, min(end.day, last.day))


class _Report:
    def __init__(self, s: Session, view: str, reporting_currency: str):
        self.s = s
        self.view = view
        self.currency = reporting_currency
        self.accounts = list(s.scalars(select(Account).order_by(Account.id)))
        self.institutions = {i.id: i.name for i in s.scalars(select(Institution))}
        owners: dict[int, list[tuple[int, int]]] = {}
        for row in s.execute(
            select(AccountOwner).order_by(AccountOwner.account_id, AccountOwner.member_id)
        ).scalars():
            owners.setdefault(row.account_id, []).append((row.member_id, row.share_bp))
        self.owners = owners
        self.member_id = parse_view(s, view)
        self.with_snapshots = set(s.scalars(select(BalanceSnapshot.account_id).distinct()))
        self._cache: dict[tuple[int, date], _Value] = {}

    def included(self, account: Account) -> bool:
        owners = self.owners.get(account.id, [])
        if self.view == "household":
            return True
        if self.view == "joint":
            return len(owners) > 1
        return any(member == self.member_id for member, _ in owners)

    def weigh(self, account: Account, amount: int) -> int:
        if self.member_id is None:
            return amount
        owners = self.owners[account.id]
        shares = [share for _, share in owners]
        index = next(i for i, (member, _) in enumerate(owners) if member == self.member_id)
        return allocate(amount, shares)[index]

    def value(self, account: Account, on: date) -> _Value:
        key = (account.id, on)
        if key not in self._cache:
            self._cache[key] = self._value(account, on)
        return self._cache[key]

    def _value(self, account: Account, on: date) -> _Value:
        if account.closed_on is not None and on > account.closed_on:
            return _Value(False, None, None, None, False)
        if account.opened_on is not None and on < account.opened_on:
            return _Value(False, None, None, None, False)
        point = balance_as_of(self.s, account.id, on)
        if point is None:
            return _Value(False, None, None, None, False)
        if account.currency == self.currency:
            return _Value(
                True, point.amount_minor, point.amount_minor, point.as_of, False, point.estimated
            )
        if point.amount_minor == 0:  # nothing to convert, so no rate is needed to count it
            return _Value(True, 0, 0, point.as_of, False, point.estimated)
        rate = fx_rate_as_of(self.s, account.currency, self.currency, on)
        if rate is None:
            return _Value(False, point.amount_minor, None, point.as_of, True)
        converted = convert(point.amount_minor, account.currency, self.currency, rate.rate_scaled)
        return _Value(True, point.amount_minor, converted, point.as_of, False, point.estimated)

    @staticmethod
    def expected_on(account: Account, on: date) -> bool:
        """Whether the account existed on that date (opened, and not yet closed)."""
        if account.opened_on is not None and on < account.opened_on:
            return False
        return account.closed_on is None or on <= account.closed_on

    def totals(self, on: date) -> _Totals:
        totals = _Totals()
        for account in self.accounts:
            if not self.included(account):
                continue
            if account.id in self.with_snapshots and self.expected_on(account, on):
                totals.expected += 1
            value = self.value(account, on)
            if not value.counted:
                continue
            totals.estimated = totals.estimated or value.estimated
            amount = self.weigh(account, value.reporting)
            totals.gross += abs(amount)
            if value.estimated:
                totals.estimated_gross += abs(amount)
            info = ACCOUNT_TYPES[account.type]
            sign = 1 if info.kind == "asset" else -1
            totals.counted += 1
            if info.kind == "asset":
                totals.assets += amount
            else:
                totals.liabilities += amount
            if effective_liquid(account):
                totals.liquid_net += sign * amount
            totals.by_type[account.type] = totals.by_type.get(account.type, 0) + amount
            totals.by_currency[account.currency] = (
                totals.by_currency.get(account.currency, 0) + sign * amount
            )
        return totals


def build_overview(
    s: Session, *, view: str, start: date, end: date, reporting_currency: str = "GBP"
) -> Overview:
    if end < start:
        raise ValueError("end must not be before start")
    if (end - start).days > 366 * 30:
        raise ValueError("date range too long (maximum 30 years)")
    report = _Report(s, view, reporting_currency)
    dates = _series_dates(start, end)

    series: list[SeriesPoint] = []
    for day in dates:
        t = report.totals(day)
        series.append(
            SeriesPoint(
                day,
                t.assets,
                t.liabilities,
                t.assets - t.liabilities,
                t.estimated,
                t.counted < t.expected,
                div_half_even(t.estimated_gross * 10_000, t.gross) if t.gross else 0,
            )
        )

    now = report.totals(end)
    net_worth = now.assets - now.liabilities

    def complete(then: _Totals) -> bool:
        # A change is withheld when that day was missing accounts that already existed: the
        # difference would be gaps in the data, not growth.
        return then.counted > 0 and then.counted >= then.expected

    def change_since(on: date) -> int | None:
        then = report.totals(on)
        return net_worth - (then.assets - then.liabilities) if complete(then) else None

    previous_point = _previous_month_point(end)
    previous = report.totals(previous_point)
    change = change_since(previous_point)
    change_year = change_since(_previous_month_point(end, 12))
    changes_by_type = sorted(
        (
            TypeChange(
                type_,
                ACCOUNT_TYPES[type_].kind,
                now.by_type.get(type_, 0) - previous.by_type.get(type_, 0)
                if complete(previous)
                else None,
            )
            for type_ in set(now.by_type) | set(previous.by_type)
        ),
        key=lambda c: (c.kind, -abs(c.change_minor or 0), c.type),
    )

    allocation = sorted(
        (
            AllocationItem(type_, ACCOUNT_TYPES[type_].kind, amount)
            for type_, amount in now.by_type.items()
        ),
        key=lambda item: (item.kind, -abs(item.amount), item.type),
    )
    exposure = sorted(
        (ExposureItem(cur, amount) for cur, amount in now.by_currency.items()),
        key=lambda item: (-abs(item.amount_gbp), item.currency),
    )

    # An account without a rate is left out of every figure on that date. Say so for the whole
    # range, not only the last day, or earlier history would look right and be wrong.
    missing: dict[int, list[date]] = {}
    for account in report.accounts:
        if report.included(account):
            for day in dates:
                if report.value(account, day).missing_fx:
                    missing.setdefault(account.id, []).append(day)

    rows: list[AccountRow] = []
    warnings: list[Warning] = []
    for account in report.accounts:
        if not report.included(account):
            continue
        if account.closed_on is not None and account.closed_on < end:
            continue
        value = report.value(account, end)
        info = ACCOUNT_TYPES[account.type]
        stale = value.counted and (end - value.last_as_of) > timedelta(days=STALE_DAYS)
        sparkline: list[int | None] = []
        for day in dates:
            point = report.value(account, day)
            sparkline.append(report.weigh(account, point.reporting) if point.counted else None)
        before = report.value(account, previous_point)
        moved = (
            report.weigh(account, value.reporting) - report.weigh(account, before.reporting)
            if value.counted and before.counted
            else None
        )
        rows.append(
            AccountRow(
                account_id=account.id,
                name=account.name,
                institution=report.institutions.get(account.institution_id, ""),
                type=account.type,
                kind=info.kind,
                currency=account.currency,
                native_balance=(
                    None if value.native is None else report.weigh(account, value.native)
                ),
                gbp_balance=(report.weigh(account, value.reporting) if value.counted else None),
                last_as_of=value.last_as_of,
                stale=stale,
                sparkline=sparkline,
                liquid=effective_liquid(account),
                estimated_months=sum(1 for day in dates if report.value(account, day).estimated),
                change_minor=moved,
            )
        )
        if account.id in missing:
            pass  # reported once below, with the dates affected
        elif account.id not in report.with_snapshots:
            warnings.append(Warning("no_snapshot", account.id, "No balance recorded yet"))
        if stale:
            warnings.append(Warning("stale", account.id, f"Last updated {value.last_as_of}"))

    by_id = {a.id: a for a in report.accounts}
    for account_id, days in missing.items():
        detail = f"No {by_id[account_id].currency}/{reporting_currency} rate on or before {days[0]}"
        if len(days) > 1:
            detail += f" (affects {len(days)} dates in range)"
        warnings.append(Warning("missing_fx", account_id, detail))

    meta = s.get(AppMeta, "data_origin")
    return Overview(
        is_demo=meta is not None and meta.value == "demo",
        view=view,
        as_of=end,
        reporting_currency=reporting_currency,
        kpis=Kpis(
            net_worth=net_worth,
            assets=now.assets,
            liabilities=now.liabilities,
            liquid_net_worth=now.liquid_net,
            change_vs_previous_month=change,
            change_vs_12_months_ago=change_year,
        ),
        series=series,
        allocation=allocation,
        liquidity=LiquiditySplit(now.liquid_net, net_worth - now.liquid_net),
        currency_exposure=exposure,
        accounts=rows,
        warnings=warnings,
        changes_by_type=changes_by_type,
    )
