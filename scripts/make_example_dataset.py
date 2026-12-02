#!/usr/bin/env python3
"""Write the synthetic example household in apps/core/tests/fixtures/synthetic/demo-household/.

Everything is made up: the people (Alex and Sam), the employers, the shops, the banks' names and
every amount. The files use the formats Njord reads (a Barclays-style CSV for the current
accounts, a Yonder-style CSV for the card, and a balances CSV), so they can be loaded into a
fresh database to try Njord without real data. Deterministic: run it again and the files are the
same. Integer pence only.

    python3 scripts/make_example_dataset.py   # writes apps/core/tests/fixtures/synthetic/demo-household/
"""

from __future__ import annotations

import csv
import io
import json
import random
from datetime import date
from pathlib import Path

OUT = (
    Path(__file__).resolve().parent.parent
    / "apps"
    / "core"
    / "tests"
    / "fixtures"
    / "synthetic"
    / "demo-household"
)
MONTHS = [(2026, m) for m in range(6, 12)]  # June to November 2026, six complete months
SEED = 20261130

# Clearly synthetic sort codes and account numbers.
ACCOUNTS = {
    "Alex Current": "11-22-33 00000101",
    "Sam Current": "11-22-33 00000202",
    "Joint Bills": "11-22-33 00000303",
}
OPENING = {"Alex Current": 2_480_00, "Sam Current": 3_120_00, "Joint Bills": 1_650_00}

GROCERS = [
    "CORNER GROCER",
    "FRESCO",
    "MARKET HALL",
    "DAILY BREAD BAKERY",
    "CHEESE CELLAR",
    "GREEN BASKET",
    "FISHMONGER BAY",
    "SPICE ROUTE DELI",
    "ORCHARD FARM SHOP",
    "MILK ROUND DAIRY",
]
EATING_OUT = ["THE ANCHOR CAFE", "NOODLE YARD", "PIZZA FORNO", "HARBOUR KITCHEN"]
TRANSPORT = ["CITYLINE TRAVEL", "METRO FARES", "FUELSTOP"]
LEISURE = ["LUMIERE CINEMA", "PAGE TURNER BOOKS", "SWIM CENTRE"]
SHOPPING = ["HOMEWARE CO", "THREADS CLOTHING", "GADGET HUT"]


def money(pence: int) -> str:
    sign = "-" if pence < 0 else ""
    return f"{sign}{abs(pence) // 100}.{abs(pence) % 100:02d}"


def uk(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def month_end(year: int, month: int) -> date:
    nxt = date(year + month // 12, month % 12 + 1, 1)
    return date.fromordinal(nxt.toordinal() - 1)


class Ledger:
    """Rows for one Barclays-style account, with its running balance at each month end."""

    def __init__(self, name: str):
        self.name = name
        self.rows: list[tuple[date, int, str, str]] = []

    def add(self, on: date, pence: int, memo: str, category: str = "") -> None:
        self.rows.append((on, pence, memo, category))

    def csv(self) -> str:
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\r\n")
        w.writerow(["Number", "Date", "Account", "Amount", "Subcategory", "Memo"])
        for n, (on, pence, memo, category) in enumerate(
            sorted(self.rows, key=lambda r: r[0]), 1
        ):
            w.writerow([n, uk(on), ACCOUNTS[self.name], money(pence), category, memo])
        return buf.getvalue()

    def balance_at(self, day: date) -> int:
        return OPENING[self.name] + sum(p for on, p, _, _ in self.rows if on <= day)


def spend(rng: random.Random, low: int, high: int) -> int:
    return -rng.randint(low, high)


def build() -> dict[str, str]:
    rng = random.Random(SEED)
    alex, sam, joint = (
        Ledger("Alex Current"),
        Ledger("Sam Current"),
        Ledger("Joint Bills"),
    )
    card: list[tuple[date, int, str, str]] = []
    card_month_total: dict[tuple[int, int], int] = {}

    for i, (y, m) in enumerate(MONTHS):

        def d(day: int, y: int = y, m: int = m) -> date:
            return date(y, m, min(day, month_end(y, m).day))

        # Income
        alex.add(
            d(25),
            3_900_00 + rng.randint(0, 3) * 25_00,
            "ACME LTD SALARY",
            "Alex salary",
        )
        sam.add(d(25), 3_250_00, "NORTHWIND CO SALARY", "Sam salary")

        # Own transfers into the bills account (the same amount leaves and arrives the same day)
        for who, ledger in (("ALEX", alex), ("SAM", sam)):
            ledger.add(d(26), -1_400_00, "TRANSFER TO JOINT BILLS", "Transfers")
            joint.add(d(26), 1_400_00, f"TRANSFER FROM {who} CURRENT", "Transfers")

        # Saving
        alex.add(d(1), -300_00, "STANDING ORDER HARBOUR SAVINGS", "Savings")
        sam.add(d(2), -200_00, "BRIGHTWAVE INVEST ISA", "Savings")

        # Bills and housing, from the joint account
        joint.add(d(2), -1_615_00, "DIRECT DEBIT HOME LENDER MORTGAGE", "Housing")
        joint.add(d(3), -168_00, "DIRECT DEBIT NORTHVALE COUNCIL", "Tax")
        joint.add(d(4), -640_00, "DIRECT DEBIT LITTLE OAKS NURSERY", "Kids")
        joint.add(
            d(5), spend(rng, 82_00, 118_00), "DIRECT DEBIT BRIGHTWIRE ENERGY", "Bills"
        )
        joint.add(d(8), -32_00, "DIRECT DEBIT FIBREWAVE BROADBAND", "Bills")
        joint.add(d(9), -38_12, "DIRECT DEBIT HARBOUR WATER", "Bills")
        joint.add(d(15), -41_77, "DIRECT DEBIT NORTHGATE INSURANCE", "Insurance")
        joint.add(d(22), -14_50, "DIRECT DEBIT TV LICENCE", "Bills")

        # Everyday spending
        for _ in range(rng.randint(6, 9)):
            joint.add(
                d(rng.randint(1, 28)),
                spend(rng, 6_00, 78_00),
                f"CARD PURCHASE {rng.choice(GROCERS)}",
                "Food",
            )
        for ledger in (alex, sam):
            for _ in range(rng.randint(2, 4)):
                ledger.add(
                    d(rng.randint(1, 28)),
                    spend(rng, 2_50, 12_00),
                    f"CARD PURCHASE {rng.choice(TRANSPORT)}",
                    "Transport",
                )
            for _ in range(rng.randint(1, 3)):
                ledger.add(
                    d(rng.randint(1, 28)),
                    spend(rng, 4_00, 35_00),
                    f"CARD PURCHASE {rng.choice(GROCERS)}",
                    "Food",
                )
        joint.add(
            d(rng.randint(10, 20)),
            spend(rng, 20_00, 90_00),
            "CARD PURCHASE LITTLE FEET SHOES",
            "Kids",
        )

        # The card: eating out, leisure and shopping; paid off in full from Alex's account
        total = 0
        for _ in range(rng.randint(6, 10)):
            kind = rng.choice(["Eating out", "Eating out", "Leisure", "Shopping"])
            payee = rng.choice(
                {"Eating out": EATING_OUT, "Leisure": LEISURE, "Shopping": SHOPPING}[
                    kind
                ]
            )
            pence = rng.randint(5_00, 64_00)
            total += pence
            card.append((d(rng.randint(1, 28)), pence, payee.title(), kind))
        card_month_total[(y, m)] = total
        if i > 0:
            prev = card_month_total[MONTHS[i - 1]]
            alex.add(d(3), -prev, "PAYMENT TO ALEX CARD", "Transfers")
            card.append((d(3), -prev, "Payment received", "Transfers"))

        # In the newest month, a few payments the bank gave no category (they wait in the Inbox)
        if i == len(MONTHS) - 1:
            joint.add(d(18), -23_99, "PAYPAL *KX88")
            sam.add(d(12), -17_40, "SQ *POPUP MARKET")
            alex.add(d(20), -30_58, "CARD PURCHASE STALL 14")

    # The card file (Yonder-style): debits are purchases, credits are payments
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(
        [
            "Date/Time of transaction",
            "Description",
            "Amount (GBP)",
            "Amount (in Charged Currency)",
            "Currency",
            "Category",
            "Debit or Credit",
            "Country",
        ]
    )
    for on, pence, desc, category in sorted(card, key=lambda r: r[0]):
        amount = money(abs(pence))
        w.writerow(
            [
                f"{on.isoformat()} 12:00:00",
                desc,
                amount,
                amount,
                "GBP",
                category,
                "Debit" if pence > 0 else "Credit",
                "GBR",
            ]
        )
    card_csv = buf.getvalue()

    # Month-end balances: the current accounts from their transactions, the rest typed by hand
    rows = [["account", "as_of", "amount", "currency"]]
    for i, (y, m) in enumerate(MONTHS):
        end = month_end(y, m)
        for ledger in (alex, sam, joint):
            rows.append(
                [ledger.name, end.isoformat(), money(ledger.balance_at(end)), "GBP"]
            )
        rows.append(
            ["Alex Card", end.isoformat(), money(card_month_total[(y, m)]), "GBP"]
        )
        rows.append(
            [
                "Joint Savings",
                end.isoformat(),
                money(12_000_00 + 300_00 * (i + 1) + 35_00 * i),
                "GBP",
            ]
        )
        rows.append(
            [
                "Sam Stocks ISA",
                end.isoformat(),
                money(18_400_00 + 200_00 * (i + 1) + rng.randint(-250_00, 450_00)),
                "GBP",
            ]
        )
        rows.append(
            [
                "Alex Pension",
                end.isoformat(),
                money(61_200_00 + 650_00 * i + rng.randint(-400_00, 900_00)),
                "GBP",
            ]
        )
        rows.append(
            ["Family Home", end.isoformat(), money(395_000_00 + 1_250_00 * i), "GBP"]
        )
        rows.append(
            ["Mortgage", end.isoformat(), money(198_400_00 - 905_00 * (i + 1)), "GBP"]
        )
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\r\n").writerows(rows)

    manifest = {
        "members": ["Alex", "Sam"],
        "accounts": [
            {
                "name": "Alex Current",
                "institution": "Northbank",
                "type": "current",
                "owners": {"Alex": 100},
                "files": ["alex-current.csv"],
            },
            {
                "name": "Sam Current",
                "institution": "Northbank",
                "type": "current",
                "owners": {"Sam": 100},
                "files": ["sam-current.csv"],
            },
            {
                "name": "Joint Bills",
                "institution": "Northbank",
                "type": "current",
                "owners": {"Alex": 50, "Sam": 50},
                "files": ["joint-bills.csv"],
            },
            {
                "name": "Alex Card",
                "institution": "Cardway",
                "type": "credit_card",
                "owners": {"Alex": 100},
                "files": ["alex-card.csv"],
            },
            {
                "name": "Joint Savings",
                "institution": "Harbour Savings",
                "type": "savings",
                "owners": {"Alex": 50, "Sam": 50},
            },
            {
                "name": "Sam Stocks ISA",
                "institution": "Brightwave Invest",
                "type": "stocks_isa",
                "owners": {"Sam": 100},
            },
            {
                "name": "Alex Pension",
                "institution": "Lumen Pensions",
                "type": "pension",
                "owners": {"Alex": 100},
            },
            {
                "name": "Family Home",
                "institution": "Valuation",
                "type": "property",
                "owners": {"Alex": 50, "Sam": 50},
            },
            {
                "name": "Mortgage",
                "institution": "Home Lender",
                "type": "mortgage",
                "owners": {"Alex": 50, "Sam": 50},
            },
        ],
    }
    return {
        "manifest.json": json.dumps(manifest, indent=2) + "\n",
        "alex-current.csv": alex.csv(),
        "sam-current.csv": sam.csv(),
        "joint-bills.csv": joint.csv(),
        "alex-card.csv": card_csv,
        "balances.csv": buf.getvalue(),
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, text in build().items():
        (OUT / name).write_bytes(text.encode("utf-8"))
        print(f"wrote {OUT / name}")


if __name__ == "__main__":
    main()
