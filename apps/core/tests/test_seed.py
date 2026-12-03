from collections import defaultdict
from datetime import date, timedelta
from urllib.parse import quote

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from njord import cli
from njord.accounts.types import ACCOUNT_TYPES
from njord.db import make_engine
from njord.exportbackup import export_json
from njord.models import (
    Account,
    AccountOwner,
    BalanceSnapshot,
    BankTransaction,
    Base,
    ForecastAssumption,
    MortgageTerm,
    PlannerBuffer,
    Position,
    SavingsGoal,
    SavingsTerm,
    ScheduledFlow,
    SecurityPrice,
    User,
)
from njord.planner import service as planner
from njord.reporting.flow import flow_focus, flow_report, resolve_period
from njord.reporting.overview import build_overview
from njord.reporting.spending import spending_report
from njord.seed import SeedRefused, seed_demo

TODAY = date(2026, 11, 29)
START = date(2024, 12, 1)


def test_seed_twice_is_refused(session):
    seed_demo(session, today=TODAY)
    session.commit()
    with pytest.raises(SeedRefused):
        seed_demo(session, today=TODAY)


def test_seed_covers_every_account_type_and_currency(session):
    seed_demo(session, today=TODAY)
    session.commit()
    accounts = list(session.scalars(select(Account)))
    assert {a.type for a in accounts} == set(ACCOUNT_TYPES)
    assert {a.currency for a in accounts} == {"GBP", "USD", "EUR"}
    shares = {
        (o.account_id): o.share_bp
        for o in session.scalars(select(AccountOwner))
        if o.share_bp == 4000
    }
    assert shares, "expected an unequal (60/40) account"


def test_seed_is_deterministic(tmp_path):
    exports = []
    for n in (1, 2):
        engine = make_engine(tmp_path / f"s{n}.db")
        Base.metadata.create_all(engine)
        with Session(engine) as s:
            seed_demo(s, today=TODAY)
            s.commit()
            exports.append(export_json(s))
        engine.dispose()
    assert exports[0] == exports[1]


def test_seeded_household_satisfies_the_view_identities(session):
    seed_demo(session, today=TODAY)
    session.commit()
    kw = dict(start=START, end=TODAY)
    household = build_overview(session, view="household", **kw)
    members = [build_overview(session, view=f"member:{m}", **kw) for m in (1, 2)]
    assert sum(m.kpis.net_worth for m in members) == household.kpis.net_worth
    for i, point in enumerate(household.series):
        assert sum(m.series[i].net_worth for m in members) == point.net_worth
    # sole-owner accounts of each member plus the joint view equal the household
    owners = {}
    for o in session.scalars(select(AccountOwner)):
        owners.setdefault(o.account_id, []).append(o.member_id)
    sole = sum(
        r.gbp_balance * (1 if r.kind == "asset" else -1)
        for r in household.accounts
        if len(owners[r.account_id]) == 1
    )
    joint = build_overview(session, view="joint", **kw)
    assert sole + joint.kpis.net_worth == household.kpis.net_worth


def test_seed_is_flagged_as_demo_and_has_a_clean_dashboard(session):
    seed_demo(session, today=TODAY)
    session.commit()
    ov = build_overview(session, view="household", start=START, end=TODAY)
    assert ov.is_demo is True
    assert ov.warnings == []  # no stale balances, no missing FX
    assert len(ov.series) >= 24
    assert ov.series[0].net_worth != 0  # history already exists at the start of the range
    assert ov.kpis.net_worth > 0 and ov.kpis.change_vs_previous_month is not None


# ---- CLI -------------------------------------------------------------------------------------


@pytest.fixture
def cli_env(tmp_path, monkeypatch):
    db = tmp_path / "cli" / "njord.db"
    monkeypatch.setenv("NJORD_DB_PATH", str(db))
    return db


def run(*argv, answers=()):
    queue = list(answers)
    return cli.main(list(argv), prompt=lambda _text: queue.pop(0))


def test_cli_full_flow_init_seed_user_backup_restore(cli_env, tmp_path):
    assert run("init-db") == 0 and cli_env.exists()
    assert run("seed-demo") == 0
    assert run("seed-demo") != 0  # refused the second time
    pw = "a long enough password"
    assert run("create-user", "--username", "alex", "--member", "Alex", answers=[pw, pw]) == 0
    engine = make_engine(cli_env)
    with Session(engine) as s:
        user = s.scalars(select(User)).one()
        assert user.username == "alex" and user.password_hash.startswith("$argon2id$")
        before = build_overview(s, view="household", start=START, end=TODAY)
    backup = tmp_path / "out" / "b.njordbak"
    phrase = "backup passphrase long"
    assert run("backup", "--out", str(backup), answers=[phrase, phrase]) == 0
    restored = tmp_path / "restored.db"
    assert run("restore", "--from", str(backup), "--to", str(restored), answers=[phrase]) == 0
    with Session(make_engine(restored)) as s:
        assert build_overview(s, view="household", start=START, end=TODAY) == before
    assert run("restore", "--from", str(backup), "--to", str(restored), answers=[phrase]) != 0


def test_cli_rejects_short_or_mismatched_passwords(cli_env):
    run("init-db")
    assert run("create-user", "--username", "x", "--member", "X", answers=["short", "short"]) != 0
    long_a, long_b = "a long enough password", "a different long password"
    assert run("create-user", "--username", "x", "--member", "X", answers=[long_a, long_b]) != 0
    with Session(make_engine(cli_env)) as s:
        assert s.scalars(select(User)).first() is None


# ---- the richer demo for the redesigned screens -------------------------------------------------

CURRENT = ("Alex Current", "Sam Current", "Joint Bills")


def _seeded(session, today=TODAY):
    seed_demo(session, today=today)
    session.commit()
    return {a.name: a for a in session.scalars(select(Account))}


def test_the_current_accounts_have_eight_complete_months_and_this_month_to_date(session):
    accounts = _seeded(session)
    months = defaultdict(set)
    for t in session.scalars(select(BankTransaction)):
        assert t.posted_on <= TODAY and t.import_batch_id is not None
        months[t.account_id].add((t.posted_on.year, t.posted_on.month))
    for name in CURRENT:
        assert sorted(months[accounts[name].id]) == [
            ((2026 * 12 + 10 - k) // 12, (2026 * 12 + 10 - k) % 12 + 1) for k in range(8, -1, -1)
        ], name
    assert set(months) == {accounts[n].id for n in CURRENT}


def test_the_demo_spends_in_every_category_the_screens_need(session):
    _seeded(session)
    rows = list(session.scalars(select(BankTransaction)))
    categories = {t.category for t in rows}
    assert {"Alex salary", "Sam salary"} <= categories
    assert {"Housing", "Bills", "Insurance", "Tax"} <= categories
    assert {"Food", "Transport", "Eating out", "Leisure", "Kids", "Shopping"} <= categories
    food = {t.description for t in rows if t.category == "Food"}
    assert {
        "Card Purchase Corner Grocer",
        "Card Purchase Fresco",
        "Card Purchase Market Hall",
    } <= food
    assert len(food) >= 10


def test_the_latest_month_flows_from_two_salaries_into_bills_spending_and_savings(session):
    _seeded(session)
    end, months = resolve_period(session, TODAY, "latest", "GBP")
    assert (end, months) == (date(2026, 10, 31), 1)  # November is still partial
    report = flow_report(session, end, months)
    labels = {n["label"]: n for n in report["nodes"]}
    assert {"Alex salary", "Sam salary"} <= {
        n["label"] for n in report["nodes"] if n["column"] == 0
    }
    assert {"Harbour Savings", "Brightwave Invest"} <= set(labels)
    assert {"Housing", "Bills", "Tax", "Insurance", "Food", "Uncategorised"} <= set(labels)
    # The contributions and top-ups are own transfers: never income, never spending.
    assert not any("Joint Bills" in n["label"] or "Transfer" in n["label"] for n in report["nodes"])
    assert all(n["usual_minor"] is not None for n in report["nodes"] if n["column"] < 2)
    food = flow_focus(session, end, months, "dst:everyday:Food")
    other = [n for n in food["nodes"] if n["id"] == "pay:everyday:Food:Other payees"]
    assert other and other[0]["folded"] >= 1 and other[0]["label"].startswith("Other payees (")
    spending = spending_report(session, end, 1)
    assert spending["internal_count"] > 0
    assert spending["against_usual"]["month"] == "2026-10"


def test_the_newest_complete_month_has_a_few_payees_without_a_category(session):
    _seeded(session)
    rows = [t for t in session.scalars(select(BankTransaction)) if t.category is None]
    assert 2 <= len({t.description for t in rows}) <= 3
    assert {(t.posted_on.year, t.posted_on.month) for t in rows} == {(2026, 10)}


def test_the_current_accounts_balances_follow_their_transactions_and_stay_positive(session):
    accounts = _seeded(session)
    for name in CURRENT:
        account = accounts[name]
        snaps = sorted(
            (s.as_of, s.amount_minor)
            for s in session.scalars(
                select(BalanceSnapshot).where(BalanceSnapshot.account_id == account.id)
            )
        )
        assert all(amount > 0 for _, amount in snaps), name
        txs = list(
            session.scalars(select(BankTransaction).where(BankTransaction.account_id == account.id))
        )
        first = min(t.posted_on for t in txs)
        for (d1, b1), (d2, b2) in zip(snaps, snaps[1:], strict=False):
            if d1 >= first - timedelta(days=1):
                moved = sum(t.amount_minor for t in txs if d1 < t.posted_on <= d2)
                assert b2 - b1 == moved, (name, d1, d2)


def test_the_demo_has_terms_a_holding_a_buffer_goals_flows_and_assumptions(session):
    accounts = _seeded(session)
    assert session.scalars(
        select(MortgageTerm).where(MortgageTerm.account_id == accounts["Mortgage"].id)
    ).all()
    assert session.scalars(
        select(SavingsTerm).where(SavingsTerm.account_id == accounts["Joint Savings"].id)
    ).all()
    position = session.scalars(select(Position)).one()
    assert position.account_id == accounts["Sam Stocks ISA"].id
    assert session.scalars(
        select(SecurityPrice).where(SecurityPrice.ticker == position.ticker)
    ).all()
    buffer = session.get(PlannerBuffer, accounts["Joint Bills"].id)
    assert buffer is not None and buffer.buffer_minor == 50_000
    assert len(session.scalars(select(SavingsGoal)).all()) == 2
    assert len(session.scalars(select(ScheduledFlow)).all()) == 2
    assert len(session.scalars(select(ForecastAssumption)).all()) >= 2


@pytest.mark.parametrize(
    "today",
    [
        date(2026, 11, 29),
        date(2026, 12, 1),
        date(2026, 1, 25),  # payday
        date(2026, 1, 30),  # a window that holds two firsts of the month
        date(2026, 2, 26),  # February: the joint statement stops before payday
        date(2026, 3, 31),
        date(2026, 7, 20),
        date(2026, 8, 24),
        date(2027, 6, 15),
    ],
)
def test_joint_bills_dips_below_its_buffer_and_the_plan_says_what_to_move(tmp_path, today):
    engine = make_engine(tmp_path / "plan.db")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        _seeded(s, today)
        for days in (30, 60, 90):
            plan = planner.build(s, today, days)
            joint = next(a for a in plan["accounts"] if a["name"] == "Joint Bills")
            assert joint["buffer_minor"] == 50_000
            assert joint["opening_minor"] >= joint["buffer_minor"], days
            assert joint["lowest_before_minor"] < joint["buffer_minor"], days
            assert [t["to_name"] for t in plan["transfers"]] == ["Joint Bills"], days
            assert plan["shortfall_minor"] == 0, days
    engine.dispose()


def test_the_demo_fills_the_redesigned_screens(app, client):
    from njord.db import session_scope

    with session_scope(app.state.engine) as s:
        seed_demo(s)  # today: the endpoints work from the real date

    def get(path):
        r = client.get(f"/api{path}")
        assert r.status_code == 200, (path, r.text)
        return r.json()

    assert get("/reports/flow")["nodes"]
    assert get("/reports/flow?view=member:1")["nodes"]
    assert get("/reports/flow/focus?node=" + quote("dst:everyday:Food"))["nodes"]
    spending = get("/reports/spending")
    assert spending["categories"] and spending["against_usual"]["categories"]
    plan = get("/planner?days=30")
    assert plan["transfers"] and plan["transfers"][0]["to_name"] == "Joint Bills"
    mortgage = next(a for a in get("/accounts") if a["type"] == "mortgage")
    view = get(f"/mortgages/{mortgage['id']}?extra_monthly=200.00")
    assert view["summary"]["repaid_on"] and view["what_if"]["interest_saved_minor"] > 0
    assert get("/markets")["holdings"]
    goals = get("/goals")
    assert len(goals) == 2 and {g["on_track"] for g in goals} == {True, False}
    # One goal in another currency, weighed in the general one at today's rate.
    holiday = next(g for g in goals if g["name"] == "Summer holiday")
    assert (holiday["goal_currency"], holiday["currency"]) == ("EUR", "GBP")
    assert (
        holiday["rate_missing"] is False and holiday["target_minor"] < holiday["goal_target_minor"]
    )
    close = get("/close/status")
    assert close["payees_need_category"] >= 2 and close["balances_missing"] == 2
    assert close["total"] == len(close["accounts"]) > 0
    assert get("/categories/suggestions")["payees"]
    assert get("/transactions?needs_category=true")["total"] >= 2
    forecast = get("/forecast?months=12")
    assert forecast["low"][-1]["net_worth"] < forecast["high"][-1]["net_worth"]
