# Example household (synthetic)

A made-up household to try Njord with, without your own statements. It lives with the test fixtures because the secret scanner only lets statement-shaped files into Git from there. Alex and Sam, six months of
statements (June to November 2026) and month-end balances. Every person, employer, shop, bank name
and amount is invented; the sort codes and account numbers are obviously fake.

| File | What it is | Format |
|---|---|---|
| `manifest.json` | The two people, nine accounts and which file belongs to which | Njord manifest (`load-files`) |
| `alex-current.csv`, `sam-current.csv`, `joint-bills.csv` | Current accounts: salaries, bills, groceries, transfers between the accounts | Barclays-style CSV export |
| `alex-card.csv` | A credit card: eating out, leisure, shopping, and the monthly repayment | Yonder-style CSV export |
| `balances.csv` | Month-end balances of every account, including savings, an ISA, a pension, the home and the mortgage | Njord balances CSV |

The newest month leaves three payments without a category, so the Inbox has payees to name, and
the two people pay into the joint account on the same day, so the money flow has own transfers to
leave out.

## Load it into a new database (never into your own)

Use a separate database file so your real data is never touched:

```bash
export NJORD_DB_PATH=/tmp/njord-example.db
apps/core/.venv/bin/python -m njord.cli init-db
apps/core/.venv/bin/python -m njord.cli load-files --manifest apps/core/tests/fixtures/synthetic/demo-household/manifest.json
apps/core/.venv/bin/python -m njord.cli create-user --username alex --member Alex
PORT=8095 scripts/serve.sh
```

Then sign in at http://localhost:8095, open **Inbox**, step 1, and add `balances.csv` under
"Balances for several accounts from a spreadsheet". `create-user` asks for a password; the member
name must be exactly `Alex` or `Sam`, or a new person is created.

To throw it away, stop the server and delete `/tmp/njord-example.db` (and its `-wal` and `-shm`
files).

## Regenerate

The files are written by `scripts/make_example_dataset.py` (deterministic: the same files every
time). `apps/core/tests/test_example_dataset.py` loads them into a temporary database on every test
run, so they keep working with the importers.

For a household made directly in the database (24 months, with mortgage terms, holdings, goals and
scheduled money), use `python -m njord.cli seed-demo` on an empty database instead.
