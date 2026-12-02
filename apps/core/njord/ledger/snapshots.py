from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.models import Account, BalanceSnapshot, FxRate
from njord.money import RATE_SCALE, invert_rate

ESTIMATE_SOURCE = "estimate"  # a reconstructed balance; a real one always wins
# A balance worked out from a market price: refreshed whenever the price is, and a real balance
# the owner typed or imported always wins over it.
MARKET_SOURCE = "market"
_SOFT = (ESTIMATE_SOURCE, MARKET_SOURCE)


class SnapshotConflict(ValueError):
    pass


class FxConflict(ValueError):
    pass


class NotFound(Exception):
    pass


@dataclass(frozen=True)
class SnapshotPoint:
    as_of: date
    amount_minor: int
    currency: str
    estimated: bool = False


@dataclass(frozen=True)
class FxRatePoint:
    as_of: date
    rate_scaled: int


def add_snapshot(
    s: Session,
    account_id: int,
    as_of: date,
    amount_minor: int,
    source: str,
    import_batch_id: int | None = None,
) -> BalanceSnapshot:
    from njord.accounts.service import AccountError

    account = s.get(Account, account_id)
    if account is None:
        raise AccountError("unknown account")
    if not source:
        raise ValueError("source is required")
    # One value per account and date, whatever its source: a value from another source must
    # never silently override (or be overridden by) this one. Correct a mistake by deleting it.
    existing = list(
        s.scalars(
            select(BalanceSnapshot)
            .where(BalanceSnapshot.account_id == account_id, BalanceSnapshot.as_of == as_of)
            .order_by(BalanceSnapshot.id)
        )
    )
    real = [snap for snap in existing if snap.source not in _SOFT]
    soft = [snap for snap in existing if snap.source in _SOFT]
    if source in _SOFT:
        if real:  # a reconstruction never overrides a real balance
            return real[0]
        same = [snap for snap in soft if snap.source == source]
        if same:
            same[0].amount_minor = amount_minor
            return same[0]
        if soft and source == ESTIMATE_SOURCE:  # a market value is better than an estimate
            return soft[0]
        for snap in soft:  # a market value replaces an estimate
            s.delete(snap)
    else:
        for snap in real:
            if snap.amount_minor != amount_minor:
                raise SnapshotConflict(
                    f"a different value ({snap.source}) is already recorded for {as_of}; "
                    "delete it first to correct it"
                )
        for snap in soft:  # a real balance replaces whatever was reconstructed for that day
            s.delete(snap)
        if real:
            return next((snap for snap in real if snap.source == source), real[0])
    snap = BalanceSnapshot(
        account_id=account_id,
        as_of=as_of,
        amount_minor=amount_minor,
        currency=account.currency,
        source=source,
        import_batch_id=import_batch_id,
    )
    s.add(snap)
    s.flush()
    return snap


def balance_as_of(s: Session, account_id: int, on: date) -> SnapshotPoint | None:
    snap = s.scalar(
        select(BalanceSnapshot)
        .where(BalanceSnapshot.account_id == account_id, BalanceSnapshot.as_of <= on)
        .order_by(BalanceSnapshot.as_of.desc(), BalanceSnapshot.id.desc())
        .limit(1)
    )
    if snap is None:
        return None
    return SnapshotPoint(
        snap.as_of, snap.amount_minor, snap.currency, snap.source == ESTIMATE_SOURCE
    )


def set_fx_rate(
    s: Session, as_of: date, base: str, quote: str, rate_scaled: int, source: str
) -> FxRate:
    existing = s.scalar(
        select(FxRate).where(
            FxRate.as_of == as_of,
            FxRate.base == base,
            FxRate.quote == quote,
            FxRate.source == source,
        )
    )
    if existing is not None:
        if existing.rate_scaled == rate_scaled:
            return existing
        raise FxConflict(f"a different {base}/{quote} rate already exists for {as_of}")
    rate = FxRate(as_of=as_of, base=base, quote=quote, rate_scaled=rate_scaled, source=source)
    s.add(rate)
    s.flush()
    return rate


def _latest(s: Session, base: str, quote: str, on: date) -> FxRate | None:
    return s.scalar(
        select(FxRate)
        .where(FxRate.base == base, FxRate.quote == quote, FxRate.as_of <= on)
        .order_by(FxRate.as_of.desc(), FxRate.id.desc())
        .limit(1)
    )


def fx_rate_as_of(s: Session, base: str, quote: str, on: date) -> FxRatePoint | None:
    """Latest stored rate (quote units per one base unit) on or before `on`."""
    if base == quote:
        return FxRatePoint(on, RATE_SCALE)
    direct = _latest(s, base, quote, on)
    inverse = _latest(s, quote, base, on)
    if direct is not None and (inverse is None or direct.as_of >= inverse.as_of):
        return FxRatePoint(direct.as_of, direct.rate_scaled)
    if inverse is not None:
        return FxRatePoint(inverse.as_of, invert_rate(inverse.rate_scaled))
    return None


def delete_snapshot(s: Session, snapshot_id: int) -> int:
    """Delete a wrong snapshot so it can be re-entered. Returns the account id."""
    snap = s.get(BalanceSnapshot, snapshot_id)
    if snap is None:
        raise NotFound("no such snapshot")
    account_id = snap.account_id
    s.delete(snap)
    s.flush()
    return account_id


def delete_fx_rate(s: Session, rate_id: int) -> None:
    rate = s.get(FxRate, rate_id)
    if rate is None:
        raise NotFound("no such exchange rate")
    s.delete(rate)
    s.flush()
