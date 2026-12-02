"""Bank transactions for API tests: a Barclays-style CSV loaded through the importer, and a small
household with a joint account. Synthetic data only."""

from api_helpers import make_account

ALEX, SAM = 1, 2  # the members the app fixture creates


def csv_rows(account, rows):
    head = "Number,Date,Account,Amount,Subcategory,Memo\r\n"
    return head + "".join(
        f"{i},{d},{account},{amt},{cat},{memo}\r\n" for i, (d, amt, cat, memo) in enumerate(rows)
    )


def load(client, acct, ref, rows):
    r = client.post(
        f"/api/imports/transactions/commit?account_id={acct['id']}",
        files={"file": ("x.csv", csv_rows(ref, rows).encode(), "text/csv")},
    )
    assert r.status_code == 200, r.text


def household(client):
    """Alex's own account, Sam's own account and a joint account shared 60/40, with a transfer
    from Alex's account into the joint one."""
    alex = make_account(client, "Alex Current", owners=[{"member_id": ALEX, "share_bp": 10000}])
    sam = make_account(client, "Sam Current", owners=[{"member_id": SAM, "share_bp": 10000}])
    joint = make_account(
        client,
        "Joint Bills",
        owners=[{"member_id": ALEX, "share_bp": 6000}, {"member_id": SAM, "share_bp": 4000}],
    )
    load(
        client,
        alex,
        "11-11-11 11111111",
        [
            ("25/11/2026", "3000.00", "Salary", "Received From Employer Ltd"),
            ("02/11/2026", "-500.00", "", "Transfer to Joint Bills"),
            ("10/11/2026", "-100.01", "Groceries", "Card Purchase Shop A"),
            ("29/11/2026", "-1.00", "Groceries", "Card Purchase Shop A"),
        ],
    )
    load(
        client,
        sam,
        "22-22-22 22222222",
        [
            ("28/11/2026", "2000.00", "Salary", "Received From Clinic Ltd"),
            ("12/11/2026", "-20.00", "Eating Out", "Card Purchase Cafe"),
            ("29/11/2026", "-1.00", "Groceries", "Card Purchase Shop A"),
        ],
    )
    load(
        client,
        joint,
        "33-33-33 33333333",
        [
            ("02/11/2026", "500.00", "", "Transfer from Alex Current Account"),
            ("03/11/2026", "-1000.01", "Housing", "Direct Debit to Lender"),
            ("14/11/2026", "-33.33", "Groceries", "Card Purchase Shop B"),
            ("29/11/2026", "-1.00", "Groceries", "Card Purchase Shop B"),
        ],
    )
    return alex, sam, joint
