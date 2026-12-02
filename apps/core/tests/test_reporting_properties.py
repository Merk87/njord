import tempfile
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy.orm import Session

from njord.accounts.service import create_account, create_institution, create_member
from njord.accounts.types import ACCOUNT_TYPES
from njord.db import make_engine
from njord.ledger.snapshots import add_snapshot, set_fx_rate
from njord.models import Base
from njord.money import allocate, convert, parse_rate
from njord.reporting.overview import build_overview

END = date(2026, 6, 30)
START = date(2026, 1, 31)
USD_RATE = parse_rate("0.8")
TYPES = [t for t, info in ACCOUNT_TYPES.items() if not info.single_owner]
DAYS = [date(2026, m, d) for m in range(1, 7) for d in (10, 28)]


@contextmanager
def fresh_session():
    with tempfile.TemporaryDirectory() as tmp:
        engine = make_engine(Path(tmp) / "p.db")
        Base.metadata.create_all(engine)
        s = Session(engine, expire_on_commit=False)
        try:
            yield s
        finally:
            s.close()
            engine.dispose()


@st.composite
def household(draw):
    n = draw(st.integers(min_value=1, max_value=6))
    accounts = []
    for _ in range(n):
        owner_ids = draw(st.lists(st.sampled_from([1, 2, 3]), min_size=1, max_size=3, unique=True))
        raw = draw(st.lists(st.integers(1, 1000), min_size=len(owner_ids), max_size=len(owner_ids)))
        total = sum(raw)
        shares = [max(1, r * 10000 // total) for r in raw]
        shares[0] += 10000 - sum(shares)
        if shares[0] < 1:
            shares = [10000 // len(raw)] * len(raw)
            shares[0] += 10000 - sum(shares)
        snaps = draw(
            st.lists(
                st.tuples(st.sampled_from(DAYS), st.integers(-(10**9), 10**9)),
                min_size=0,
                max_size=3,
                unique_by=lambda t: t[0],
            )
        )
        accounts.append(
            {
                "type": draw(st.sampled_from(TYPES)),
                "currency": draw(st.sampled_from(["GBP", "USD"])),
                "owners": dict(zip(sorted(owner_ids), shares, strict=True)),
                "snaps": snaps,
            }
        )
    return accounts


def _load(s, spec):
    for name in ("Alex", "Sam", "Sage"):
        create_member(s, name)
    bank = create_institution(s, "Bank")
    set_fx_rate(s, date(2025, 1, 1), "USD", "GBP", USD_RATE, "manual")
    for i, acc in enumerate(spec):
        a = create_account(
            s,
            institution_id=bank.id,
            name=f"A{i}",
            type=acc["type"],
            currency=acc["currency"],
            owners=acc["owners"],
        )
        for day, amount in acc["snaps"]:
            add_snapshot(s, a.id, day, amount, "manual")
    s.commit()


def _oracle(spec, on=END):
    """Independent plain-Python valuation: (kind, gbp, owners) per account with a snapshot."""
    rows = []
    for acc in spec:
        past = sorted((d, v) for d, v in acc["snaps"] if d <= on)
        if not past:
            continue
        native = past[-1][1]
        gbp = native if acc["currency"] == "GBP" else convert(native, "USD", "GBP", USD_RATE)
        rows.append((ACCOUNT_TYPES[acc["type"]].kind, acc["type"], gbp, acc["owners"]))
    return rows


def _net(rows):
    assets = sum(g for k, _, g, _ in rows if k == "asset")
    liabs = sum(g for k, _, g, _ in rows if k == "liability")
    return assets, liabs, assets - liabs


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(household())
def test_views_match_an_independent_oracle_and_partition_the_household(spec):
    with fresh_session() as s:
        _load(s, spec)
        rows = _oracle(spec)

        household_ov = build_overview(s, view="household", start=START, end=END)
        assert (
            household_ov.kpis.assets,
            household_ov.kpis.liabilities,
            household_ov.kpis.net_worth,
        ) == _net(rows)

        joint_rows = [r for r in rows if len(r[3]) > 1]
        joint = build_overview(s, view="joint", start=START, end=END)
        assert (joint.kpis.assets, joint.kpis.liabilities, joint.kpis.net_worth) == _net(joint_rows)

        # sole-owner accounts of each member + joint == household
        sole = [r for r in rows if len(r[3]) == 1]
        assert _net(joint_rows)[2] + _net(sole)[2] == _net(rows)[2]

        members = [build_overview(s, view=f"member:{m}", start=START, end=END) for m in (1, 2, 3)]
        for field_name in ("assets", "liabilities", "net_worth"):
            assert sum(getattr(m.kpis, field_name) for m in members) == getattr(
                household_ov.kpis, field_name
            )
        # per-member figures equal the share-weighted oracle
        for m_id, ov in zip((1, 2, 3), members, strict=True):
            expected = []
            for kind, type_, gbp, owners in rows:
                if m_id in owners:
                    ordered = sorted(owners)
                    part = allocate(gbp, [owners[o] for o in ordered])[ordered.index(m_id)]
                    expected.append((kind, type_, part, owners))
            assert (ov.kpis.assets, ov.kpis.liabilities, ov.kpis.net_worth) == _net(expected)

        # every series point and every allocation line also sums exactly
        for i, point in enumerate(household_ov.series):
            assert sum(m.series[i].net_worth for m in members) == point.net_worth
        by_type = {a.type: a.amount for a in household_ov.allocation}
        for type_, amount in by_type.items():
            assert sum({a.type: a.amount for a in m.allocation}.get(type_, 0) for m in members) == (
                amount
            )
        # liquidity split always adds back to net worth
        assert (
            household_ov.liquidity.liquid + household_ov.liquidity.illiquid
            == household_ov.kpis.net_worth
        )
