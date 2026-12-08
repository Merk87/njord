"""Synthetic demo household. Entirely made up: no real institutions, people, employers or amounts.

Deterministic for a given `today` (fixed RNG seeds) and integer-only.

Besides 24 months of balances for every account, the three current accounts get bank
transactions for the last 8 complete months and the current month to date: salaries, the
household's bills from Joint Bills, everyday spending, monthly contributions from each personal
account to Joint Bills, payments into the savings institutions, and a few payees still without a
category in the newest complete month. Their balances are worked out from those transactions, so
statements and balances agree; Joint Bills is topped up from Alex Current when it runs low. A
childminder starting tomorrow is a scheduled payment the contributions do not cover, so the cash
plan sees Joint Bills dip below its buffer and suggests a move from Alex Current.
"""

import hashlib
import random
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.accounts.service import create_account, create_institution, create_member
from njord.dates import last_day
from njord.flows.service import create_flow
from njord.forecast.service import create_goal, set_growth
from njord.ledger.snapshots import add_snapshot, set_fx_rate
from njord.models import (
    Account,
    AppMeta,
    BankTransaction,
    HouseholdMember,
    ImportBatch,
    Institution,
    PlannerBuffer,
    Position,
    SecurityPrice,
)
from njord.mortgage.service import add_term as add_mortgage_term
from njord.mortgage.service import configure as configure_mortgage
from njord.savings.service import add_term as add_savings_term

MONTHS = 24
TX_MONTHS = 8  # complete months of bank transactions before the current month
A, S = "Alex", "Sam"
BOTH = {A: 5000, S: 5000}

# name, institution, type, currency, owners, style, opening, monthly add, monthly growth bp range
SPECS = [
    ("Alex Current", "Northbank", "current", "GBP", {A: 10000}, "noise", 2_800_00, 0, (0, 0)),
    ("Sam Current", "Northbank", "current", "GBP", {S: 10000}, "noise", 3_100_00, 0, (0, 0)),
    ("Joint Bills", "Northbank", "current", "GBP", BOTH, "noise", 1_500_00, 0, (0, 0)),
    (
        "Joint Savings",
        "Harbour Savings",
        "savings",
        "GBP",
        BOTH,
        "drift",
        12_000_00,
        450_00,
        (20, 35),
    ),
    (
        "Emergency Fund",
        "Harbour Savings",
        "savings",
        "GBP",
        {A: 10000},
        "drift",
        6_000_00,
        200_00,
        (20, 35),
    ),
    (
        "Alex Cash ISA",
        "Harbour Savings",
        "cash_isa",
        "GBP",
        {A: 10000},
        "drift",
        9_500_00,
        300_00,
        (25, 35),
    ),
    (
        "Sam Stocks ISA",
        "Brightwave Invest",
        "stocks_isa",
        "GBP",
        {S: 10000},
        "drift",
        18_000_00,
        400_00,
        (-300, 500),
    ),
    (
        "Sam USD Brokerage",
        "Brightwave Invest",
        "investment",
        "USD",
        {S: 10000},
        "drift",
        14_000_00,
        0,
        (-400, 600),
    ),
    (
        "Alex EUR Travel",
        "Northbank",
        "savings",
        "EUR",
        {A: 10000},
        "drift",
        3_200_00,
        50_00,
        (0, 5),
    ),
    (
        "Alex Pension",
        "Pension Co",
        "pension",
        "GBP",
        {A: 10000},
        "drift",
        64_000_00,
        550_00,
        (-200, 400),
    ),
    (
        "Sam Pension",
        "Pension Co",
        "pension",
        "GBP",
        {S: 10000},
        "drift",
        41_000_00,
        480_00,
        (-200, 400),
    ),
    (
        "Family Home",
        "Home Lender",
        "property",
        "GBP",
        {A: 6000, S: 4000},
        "drift",
        385_000_00,
        0,
        (0, 60),
    ),
    (
        "Classic Car",
        "Home Lender",
        "other_asset",
        "GBP",
        {A: 10000},
        "drift",
        18_500_00,
        0,
        (-20, 20),
    ),
    (
        "Mortgage",
        "Home Lender",
        "mortgage",
        "GBP",
        {A: 6000, S: 4000},
        "drift",
        212_000_00,
        -900_00,
        (0, 0),
    ),
    ("Alex Credit Card", "Northbank", "credit_card", "GBP", {A: 10000}, "noise", 900_00, 0, (0, 0)),
    ("Car Loan", "Home Lender", "loan", "GBP", {S: 10000}, "drift", 9_000_00, -250_00, (0, 0)),
    (
        "Family Loan",
        "Home Lender",
        "other_liability",
        "GBP",
        BOTH,
        "drift",
        4_000_00,
        -100_00,
        (0, 0),
    ),
]

ALEX, SAM, JOINT = "Alex Current", "Sam Current", "Joint Bills"
# Balances the day before the first month with transactions; later ones follow from the payments.
OPENING = {ALEX: 3_000_00, SAM: 3_200_00, JOINT: 4_200_00}
JOINT_FLOOR = 900_00  # Alex tops Joint Bills back up to this on the 22nd when it has run lower
JOINT_BUFFER = 500_00
TOP_UP_DAY = 22
# Money in and the bills of Joint Bills: the contributions cover what it pays today, but not the
# childminder that starts tomorrow (a scheduled payment), so the cash plan sees it dip.
ALEX_SALARY, SAM_SALARY = 4_200_00, 2_520_00
PAYDAY = 25  # both are paid, and both contributions leave, on the same day
ALEX_TO_JOINT, SAM_TO_JOINT = 1_950_00, 1_550_00
CHILDMINDER = 800_00
BILLS = (  # day, amount, payee, category
    (2, 1_615_00, "Direct Debit to Home Lender Mortgage", "Housing"),
    (4, 640_00, "Direct Debit to Little Oaks Nursery", "Kids"),
    (7, 176_00, "Direct Debit to Northvale Council Tax", "Tax"),
    (10, 58_40, "Direct Debit to Shieldwell Insurance", "Insurance"),
    (12, 41_20, "Direct Debit to Clearwater Water", "Bills"),
    (20, 36_00, "Direct Debit to Fibrelane Broadband", "Bills"),
)
ENERGY_POUNDS = {
    1: 185,
    2: 170,
    3: 150,
    4: 120,
    5: 100,
    6: 95,
    7: 95,
    8: 95,
    9: 105,
    10: 130,
    11: 160,
    12: 180,
}
SMALL_FOOD = (
    "Green Basket",
    "Daily Bread Bakery",
    "Fishmonger Bay",
    "Orchard Farm Shop",
    "Spice Route Deli",
    "Village Butcher",
    "Cheese Cellar",
    "Milk Round Dairy",
    "Harvest Wholefoods",
)
UNCATEGORISED = (  # payees still waiting for a category in the newest complete month
    (ALEX, 9, 64_99, "Card Purchase Pixel Fix Repairs"),
    (SAM, 16, 38_50, "Card Purchase Hollow Garden Centre"),
    (JOINT, 21, 25_00, "Card Purchase Brightside Window Cleaning"),
)
# Balances typed by hand that are still missing for the newest month end, so closing that month
# has something to do.
TYPED_LATER = ("Alex Pension", "Classic Car")
TICKER = "NJDEMO"  # a made-up listing: prices are stored here, never fetched
TICKER_SHARES = 250


class SeedRefused(Exception):
    pass


@dataclass(frozen=True)
class _Tx:
    account: str
    on: date
    amount: int
    description: str
    category: str | None


def _first_of(day: date, months_back: int) -> date:
    index = day.year * 12 + day.month - 1 - months_back
    return date(index // 12, index % 12 + 1, 1)


def _points(today: date) -> list[date]:
    points = {today}
    year, month = today.year, today.month
    for _ in range(MONTHS):
        month -= 1
        if month == 0:
            year, month = year - 1, 12
        points.add(last_day(year, month))
    return sorted(points)


def _by_name(s: Session, model, name: str):
    return s.scalar(select(model).where(model.name == name))


def _month_rows(rng: random.Random, first: date, newest_complete: bool) -> list[_Tx]:
    """One month of payments on the three current accounts, before any top-up."""
    last = last_day(first.year, first.month)
    rows: list[_Tx] = []

    def add(account: str, day: int, amount: int, description: str, category: str | None):
        on = date(first.year, first.month, min(day, last.day))
        rows.append(_Tx(account, on, amount, description, category))

    def card(account: str, payee: str, low: int, high: int, category: str, day: int = 0):
        add(
            account,
            day or rng.randint(2, 27),
            -rng.randint(low, high),
            f"Card Purchase {payee}",
            category,
        )

    # Income, and the contributions to the joint account (paired, so they are own transfers).
    add(
        ALEX,
        PAYDAY,
        ALEX_SALARY + rng.randint(-20_00, 20_00),
        "Received From Example Works Ltd",
        "Alex salary",
    )
    add(
        SAM,
        PAYDAY,
        SAM_SALARY + rng.randint(-15_00, 15_00),
        "Received From Sample Clinic Ltd",
        "Sam salary",
    )
    add(ALEX, 10, 240_00, "Received From Maple Tutoring Ltd", "Other income")
    add(ALEX, PAYDAY, -ALEX_TO_JOINT, "Standing order to Joint Bills", "Transfers")
    add(JOINT, PAYDAY, ALEX_TO_JOINT, "Standing order from Alex Current", "Transfers")
    add(SAM, PAYDAY, -SAM_TO_JOINT, "Standing order to Joint Bills", "Transfers")
    add(JOINT, PAYDAY, SAM_TO_JOINT, "Standing order from Sam Current", "Transfers")
    # Saved: payments into institutions that hold only the household's savings.
    add(ALEX, 3, -600_00, "Standing order to Harbour Savings", "Savings")
    add(ALEX, 6, -800_00, "Bill payment to Harbour Savings ISA", "Savings")
    add(SAM, 8, -500_00, "Bill payment to Brightwave Invest ISA", "Savings")
    add(JOINT, 5, -450_00, "Standing order to Harbour Savings", "Savings")
    # Housing and bills.
    for day, amount, description, category in BILLS:
        add(JOINT, day, -amount, description, category)
    energy = ENERGY_POUNDS[first.month] * 100 + rng.randint(-8_00, 8_00)
    add(JOINT, 15, -energy, "Direct Debit to Brightspark Energy", "Bills")
    # Everyday.
    for day, shop in ((6, "Fresco"), (13, "Market Hall"), (20, "Fresco"), (27, "Market Hall")):
        card(JOINT, shop, 68_00, 118_00, "Food", day)
    card(ALEX, "Corner Grocer", 6_00, 24_00, "Food")
    card(ALEX, "Corner Grocer", 4_00, 18_00, "Food", last.day)  # every account runs to month end
    card(SAM, "Fresco", 5_00, 19_00, "Food", last.day)
    for n, shop in enumerate(SMALL_FOOD):
        card(ALEX if n % 2 == 0 else SAM, shop, 4_00, 36_00, "Food")
    for _ in range(3):
        card(ALEX, "Cityline Rail", 8_00, 46_00, "Transport")
    for _ in range(2):
        card(SAM, "Fuel Stop", 38_00, 72_00, "Transport")
    card(ALEX, rng.choice(("Olive Tree Cafe", "Noodle Bar")), 9_00, 42_00, "Eating out")
    card(ALEX, "Noodle Bar", 9_00, 30_00, "Eating out")
    card(SAM, rng.choice(("Pizza Corner", "Olive Tree Cafe")), 12_00, 48_00, "Eating out")
    add(ALEX, 9, -35_00, "Direct Debit to Fit Hub Gym", "Leisure")
    add(ALEX, 17, -10_99, "Direct Debit to Streamly", "Leisure")
    card(SAM, "Pinewood Cinema", 14_00, 32_00, "Leisure")
    card(ALEX, rng.choice(("Homeware Hub", "Bookworm Books")), 12_00, 85_00, "Shopping")
    card(SAM, "Threads Clothing", 18_00, 95_00, "Shopping")
    add(SAM, 18, -32_00, "Direct Debit to Splash Swim School", "Kids")
    if first.month % 3 == 0:
        card(SAM, "Toybox", 15_00, 45_00, "Kids")
    if newest_complete:
        for account, day, amount, description in UNCATEGORISED:
            add(account, day, -amount, description, None)
    return rows


def _transactions(today: date) -> list[_Tx]:
    """Every payment of the demo, in date order, with Joint Bills topped up when it runs low."""
    rng = random.Random(20261201)
    current = date(today.year, today.month, 1)
    month_end = last_day(today.year, today.month)
    # One account's statement for the current month is not in yet, so the month stays partial.
    cutoff = {ALEX: today, SAM: today, JOINT: min(today, month_end - timedelta(days=4))}
    out: list[_Tx] = []
    joint = OPENING[JOINT]
    for back in range(TX_MONTHS, -1, -1):
        first = _first_of(today, back)
        rows = _month_rows(rng, first, back == 1)
        # Both sides of a move into Joint Bills stop where its statement does.
        rows = [
            r
            for r in rows
            if first < current
            or r.on <= cutoff[JOINT if "Joint Bills" in r.description else r.account]
        ]
        top_up_on = date(first.year, first.month, TOP_UP_DAY)
        before = sum(r.amount for r in rows if r.account == JOINT and r.on <= top_up_on)
        if joint + before < JOINT_FLOOR and top_up_on <= cutoff[JOINT]:
            need = JOINT_FLOOR - (joint + before)
            amount = -(-need // 50_00) * 50_00
            if amount in (ALEX_TO_JOINT, SAM_TO_JOINT):  # never the size of a standing order
                amount += 10_00
            rows.append(_Tx(ALEX, top_up_on, -amount, "Transfer to Joint Bills", "Transfers"))
            rows.append(
                _Tx(JOINT, top_up_on, amount, "Transfer from Alex Current Account", "Transfers")
            )
        joint += sum(r.amount for r in rows if r.account == JOINT)
        out.extend(rows)
    return out  # in the order made: stable, so ids and row keys are too


def _balance_on(txs: list[_Tx], account: str, opening_on: date, day: date) -> int:
    return OPENING[account] + sum(
        t.amount for t in txs if t.account == account and opening_on < t.on <= day
    )


def _add_transactions(
    s: Session, accounts: dict[str, Account], txs: list[_Tx], today: date
) -> None:
    """The payments, each month of each account as if it came from its own statement file."""
    batches: dict[tuple[str, str], ImportBatch] = {}
    sizes = Counter((t.account, f"{t.on.year:04d}-{t.on.month:02d}") for t in txs)
    for n, t in enumerate(txs):
        month = f"{t.on.year:04d}-{t.on.month:02d}"
        batch = batches.get((t.account, month))
        if batch is None:
            made = last_day(t.on.year, t.on.month) + timedelta(days=2)
            batch = ImportBatch(
                file_sha256=hashlib.sha256(f"njord-demo|{t.account}|{month}".encode()).hexdigest(),
                parser="demo/1",
                row_count=sizes[(t.account, month)],
                account_id=accounts[t.account].id,
                created_at=datetime.combine(min(made, today), time(9)),
            )
            s.add(batch)
            s.flush()
            batches[(t.account, month)] = batch
        s.add(
            BankTransaction(
                account_id=accounts[t.account].id,
                posted_on=t.on,
                amount_minor=t.amount,
                currency="GBP",
                description=t.description,
                category=t.category,
                row_key=f"demo-{n:06d}",
                import_batch_id=batch.id,
            )
        )
    s.flush()


def _extras(
    s: Session, accounts: dict[str, Account], balances: dict[str, list], today: date
) -> None:
    """Mortgage and savings terms, a share holding, a buffer, goals, flows and assumptions."""
    mortgage = accounts["Mortgage"].id
    configure_mortgage(s, mortgage, 2, "monthly")
    add_mortgage_term(s, mortgage, _first_of(today, 30), 42_900, 1_615_00)

    savings = accounts["Joint Savings"].id
    start = _first_of(today, 14)
    fixed_until = _first_of(today, -7) - timedelta(days=1)
    add_savings_term(s, savings, start, 43_500, fixed_until)
    add_savings_term(s, savings, fixed_until + timedelta(days=1), 31_000, None)

    # A share holding worth what the account holds: its price follows the account's balance.
    isa = accounts["Sam Stocks ISA"].id
    bought = _first_of(today, 12) - timedelta(days=1)
    for day, balance in balances["Sam Stocks ISA"]:
        if day >= bought and balance > 0:
            close = balance * 10_000 // TICKER_SHARES  # millionths of a pound per share
            s.add(SecurityPrice(ticker=TICKER, as_of=day, close_scaled=close, currency="GBP"))
            if day == bought:
                s.add(
                    Position(
                        account_id=isa,
                        ticker=TICKER,
                        kind="open_market",
                        as_of=bought,
                        shares_micro=TICKER_SHARES * 1_000_000,
                        price_scaled=close,
                    )
                )
    s.add(PlannerBuffer(account_id=accounts[JOINT].id, buffer_minor=JOINT_BUFFER))

    create_flow(
        s,
        name="Joint saving",
        direction="in",
        amount_minor=450_00,
        currency="GBP",
        frequency="monthly",
        day=5,
        start_date=_first_of(today, TX_MONTHS),
        end_date=None,
        account_id=savings,
        owners=None,
    )
    tomorrow = today + timedelta(days=1)
    create_flow(  # first due tomorrow (or on the 1st), so the plan always meets it
        s,
        name="Childminder",
        direction="out",
        amount_minor=CHILDMINDER,
        currency="GBP",
        frequency="monthly",
        day=tomorrow.day if tomorrow.day <= 28 else 1,
        start_date=tomorrow,
        end_date=None,
        account_id=accounts[JOINT].id,
        owners=None,
    )
    create_goal(s, today, "House deposit", 40_000_00, _first_of(today, -36), savings, 0)
    # Saved in euros for a trip abroad: a goal in another currency, weighed in pounds.
    create_goal(s, today, "Summer holiday", 2_800_00, _first_of(today, -8), None, 750_00, "EUR")
    for name, ppm in (
        ("Sam Stocks ISA", 50_000),
        ("Sam USD Brokerage", 55_000),
        ("Alex Pension", 45_000),
        ("Sam Pension", 45_000),
        ("Family Home", 20_000),
    ):
        set_growth(s, accounts[name].id, ppm)


def seed_demo(s: Session, today: date | None = None) -> None:
    today = today or date.today()
    if s.scalar(select(Account.id).limit(1)) is not None:
        raise SeedRefused("the database already has accounts; seed an empty database only")
    rng = random.Random(20261129)
    members = {
        name: _by_name(s, HouseholdMember, name) or create_member(s, name) for name in (A, S)
    }
    institutions: dict[str, Institution] = {}
    dates = _points(today)
    txs = _transactions(today)
    opening_on = _first_of(today, TX_MONTHS) - timedelta(days=1)
    accounts: dict[str, Account] = {}
    balances: dict[str, list[tuple[date, int]]] = {}
    last_month_end = date(today.year, today.month, 1) - timedelta(days=1)

    for name, inst_name, type_, currency, owners, style, opening, add, (lo, hi) in SPECS:
        institution = institutions.get(inst_name)
        if institution is None:
            institution = institutions[inst_name] = create_institution(s, inst_name)
        account = accounts[name] = create_account(
            s,
            institution_id=institution.id,
            name=name,
            type=type_,
            currency=currency,
            owners={members[m].id: share for m, share in owners.items()},
        )
        balance = opening
        history = balances[name] = []
        for index, day in enumerate(dates):
            if name in OPENING:
                if day >= opening_on:
                    balance = _balance_on(txs, name, opening_on, day)
                else:  # before the statements: a balance near where they start
                    start = OPENING[name]
                    balance = start + rng.randint(-(start // 5), start // 5)
            elif style == "noise":
                balance = opening + rng.randint(-(opening // 3), opening // 3)
            elif index > 0:
                growth = rng.randint(lo, hi)
                balance = max(0, balance * (10_000 + growth) // 10_000 + add)
            history.append((day, balance))
            if day == last_month_end and name in TYPED_LATER:
                continue  # still to be typed in when the month is closed
            add_snapshot(s, account.id, day, balance, "seed")

    for day in dates:
        set_fx_rate(s, day, "USD", "GBP", 78_000_000 + rng.randint(0, 4_000_000), "seed")
        set_fx_rate(s, day, "EUR", "GBP", 84_000_000 + rng.randint(0, 3_000_000), "seed")
    _add_transactions(s, accounts, txs, today)
    _extras(s, accounts, balances, today)
    s.merge(AppMeta(key="data_origin", value="demo"))
    s.flush()
