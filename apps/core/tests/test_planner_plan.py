from datetime import date

from njord.planner.detect import Item
from njord.planner.plan import AccountState, build_plan, occurrences

D = date
TODAY = D(2026, 11, 30)


def item(account, direction, amount, day, label="x", key=None):
    return Item(
        account,
        key or f"{label}-{account}-{day}",
        direction,
        label,
        amount,
        day,
        6,
        D(2026, 11, day),
        False,
    )


def test_occurrences_start_tomorrow_and_clamp_short_months():
    assert occurrences(31, D(2026, 2, 1), D(2026, 3, 1)) == [D(2026, 2, 28)]
    assert occurrences(15, D(2026, 12, 1), D(2026, 12, 31)) == [D(2026, 12, 15)]
    assert occurrences(1, D(2026, 12, 1), D(2027, 1, 1)) == [D(2026, 12, 1), D(2027, 1, 1)]
    assert occurrences(5, D(2026, 12, 6), D(2026, 12, 31)) == []


def _world(pay_opening=100_000):
    accounts = [
        AccountState(1, "Pay", pay_opening, 20_000),
        AccountState(2, "Joint", 50_000, 10_000),
        AccountState(3, "Partner", 10_000, 5_000),
    ]
    items = [
        item(1, "in", 300_000, 24, "salary"),
        item(1, "out", 40_000, 5, "own bill"),
        item(2, "in", 180_000, 6, "rent"),
        item(2, "out", 250_000, 7, "mortgage"),
        item(2, "out", 30_000, 15, "bills"),
        item(3, "out", 15_000, 10, "phone"),
    ]
    return accounts, items


def test_each_account_is_followed_day_by_day_and_its_low_point_found():
    accounts, items = _world()
    plan = build_plan(accounts, items, TODAY, 31)
    joint = next(a for a in plan.accounts if a.account.id == 2)
    # 500.00 +1,800 on 6th = 2,300; -2,500 on 7th = -200; -300 on 15th = -500
    assert joint.lowest_before == -50_000
    assert joint.first_breach == D(2026, 12, 7)  # the first day it drops below the 100.00 buffer
    assert joint.need == 60_000
    assert joint.lowest == 10_000  # after the transfer it never goes under its buffer


def test_the_account_that_receives_the_salary_funds_the_others_before_they_run_short():
    accounts, items = _world()
    plan = build_plan(accounts, items, TODAY, 31)
    assert plan.source_id == 1
    got = {(t.to_id, t.by): t.amount for t in plan.transfers}
    # Joint needs 100.00 + 500.00 = 600.00 by the 6th; Partner needs 50.00 + 50.00 = 100.00 by the 9th
    assert got[(2, D(2026, 12, 6))] == 60_000
    assert got[(3, D(2026, 12, 9))] == 10_000
    assert all(t.suggested % 1000 == 0 and t.suggested >= t.amount for t in plan.transfers)


def test_the_source_is_checked_after_sending_and_a_real_shortfall_is_reported():
    accounts, items = _world(pay_opening=50_000)  # only 500.00 in the paying account
    plan = build_plan(accounts, items, TODAY, 31)
    pay = next(a for a in plan.accounts if a.account.id == 1)
    # 500 -400 = 100 (5th), -600 = -500 (6th), -100 = -600 (9th), +3,000 on the 24th
    assert pay.lowest == -60_000
    assert plan.shortfall == 20_000 + 60_000  # buffer 200.00 plus the 600.00 it goes under


def test_an_account_that_never_runs_short_needs_nothing():
    accounts = [AccountState(1, "Pay", 900_000, 20_000)]
    plan = build_plan(accounts, [item(1, "in", 100_000, 24), item(1, "out", 5_000, 5)], TODAY, 31)
    assert plan.transfers == [] and plan.shortfall == 0
    assert plan.accounts[0].need == 0


def test_an_account_already_under_its_buffer_needs_money_at_once():
    accounts = [AccountState(1, "Pay", 900_000, 20_000), AccountState(2, "Joint", 1_000, 10_000)]
    plan = build_plan(accounts, [item(1, "in", 500_000, 24)], TODAY, 31)
    (t,) = plan.transfers
    assert (t.to_id, t.amount, t.by) == (2, 9_000, D(2026, 12, 1))


def test_with_no_income_anywhere_there_is_no_source_and_no_transfers():
    plan = build_plan([AccountState(1, "A", 0, 0)], [item(1, "out", 100, 5)], TODAY, 31)
    assert plan.source_id is None and plan.transfers == []
    assert plan.accounts[0].need == 100


def test_on_a_shared_day_the_money_in_counts_before_the_money_out():
    accounts = [AccountState(1, "Pay", 10_000, 5_000)]
    items = [item(1, "in", 300_000, 24, "salary"), item(1, "out", 200_000, 24, "card")]
    plan = build_plan(accounts, items, TODAY, 31)
    # 100.00 + 3,000.00 - 2,000.00: the card is paid out of the salary, not before it
    assert plan.accounts[0].lowest == 10_000 and plan.accounts[0].need == 0


def test_every_day_of_the_plan_has_its_closing_balance_with_and_without_the_transfers():
    accounts, items = _world()
    plan = build_plan(accounts, items, TODAY, 31)
    joint = next(a for a in plan.accounts if a.account.id == 2)
    days = [on for on, _ in joint.daily]
    assert days[0] == D(2026, 12, 1) and days[-1] == D(2026, 12, 31) and len(days) == 31
    assert [on for on, _ in joint.daily_before] == days
    before = dict(joint.daily_before)
    assert before[D(2026, 12, 5)] == 50_000  # nothing has happened yet
    assert before[D(2026, 12, 6)] == 230_000
    assert before[D(2026, 12, 7)] == -20_000
    assert before[D(2026, 12, 31)] == -50_000
    assert min(before.values()) == joint.lowest_before
    after = dict(joint.daily)
    transfer = plan.transfers[0]
    assert after[transfer.by] - before[transfer.by] == transfer.amount
    assert min(after.values()) == joint.lowest and joint.daily[-1][1] == joint.closing
    pay = next(a for a in plan.accounts if a.account.id == 1)  # the account that sends it
    sent = sum(t.amount for t in plan.transfers)  # to Joint and to Partner
    assert pay.daily[-1][1] == pay.closing and pay.daily_before[-1][1] == pay.closing + sent


def test_without_a_source_the_days_are_the_same_before_and_after():
    plan = build_plan([AccountState(1, "Only", 10_000, 0)], [item(1, "out", 3_000, 10)], TODAY, 10)
    only = plan.accounts[0]
    assert only.daily == only.daily_before
    assert [b for _, b in only.daily] == [10_000] * 9 + [7_000]
