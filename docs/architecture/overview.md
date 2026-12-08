# Architecture overview

Status: proposed in Phase 0, approved by the owner on 2026-11-29 (ledger approach, MVP scope and ownership model). Details below may be refined through ADRs.

## Shape

A modular monolith. One backend process, one SQLite database, one frontend bundle. Connectors are modules inside the backend. Nothing is split into services unless a documented isolation or operational requirement appears.

```
React/TS dashboard  ──HTTP/JSON──▶  FastAPI app
                                      ├─ accounts      households, institutions, accounts, ownership
                                      ├─ ledger        money, balances, (later) postings
                                      ├─ imports       CSV and PDF statements, the Inbox, preview, commit, provenance
                                      │    ├─ any_csv.py   reads any bank's CSV as text: encoding, delimiter, header, dates, amounts
                                      │    ├─ formats.py   stored mappings (schema-validated data), the guess, the balance check
                                      │    └─ undo.py      lists an account's imports; undoes one (payments and balances out, batch kept)
                                      ├─ documents     PDF text extraction with limits
                                      ├─ categories    category rules and suggestions
                                      ├─ fx            exchange rates (typed, or fetched from Frankfurter)
                                      ├─ markets       share prices, holdings, RSU packages
                                      ├─ mortgage      terms, overpayments, schedule
                                      ├─ savings       fixed-rate terms
                                      ├─ flows         scheduled money in and out
                                      ├─ forecast      net worth projection and goals
                                      ├─ planner       the cash plan: recurring payments, buffers, moves
                                      ├─ history       balances between snapshots
                                      ├─ close         the month close
                                      ├─ reporting     all dashboard numbers
                                      └─ security      auth, sessions, audit, encryption helpers
                                          │
                                       SQLAlchemy 2 + Alembic
                                          │
                                       SQLite (WAL, FKs on)
```

Later modules: `connectors` (parked, ADR 0008) and `reconciliation`. Create each directory when the phase needs it.

## Stack

- Backend: Python, FastAPI, SQLAlchemy 2, Alembic, SQLite.
- Frontend: React, TypeScript, Vite, Tailwind, Recharts; hand-written components (ADR 0007) on the Corriente design system (ADR 0009).
- Tests: pytest (with property-based tests for money and ownership), Vitest.
- Deployment (Phase 6): Docker Compose on a private VPS.

## Money rules

- Stored as integer minor units with an ISO 4217 code. The exponent comes from the currency (JPY has 0, GBP has 2).
- FX rates are stored as scaled integers or decimal strings with their source and date. Never as floats.
- Rounding happens at defined points only and is covered by tests.
- Historical reports use the rate stored for that date.

## Ownership

Ownership lives on the account or asset as shares in basis points (10,000 = 100%) per member. Default for a joint account is 5,000 / 5,000. Shares per account must sum to 10,000.

- Household view: each account counted once, at full value.
- Individual view: balance × that member's share.
- Joint view: accounts with more than one owner, at full value.
- ISAs have a single owner. Per-person tax-year allowance tracking arrives in Phase 4.

Because personal views are derived from account-level balances, joint assets cannot be double-counted by transaction handling.

## MVP data model

| Table | Key fields |
|---|---|
| `household_member` | id, display name |
| `institution` | id, name |
| `account` | id, institution, type, currency, status, liquidity class, metadata, entity (personal) |
| `account_owner` | account, member, share_bp |
| `balance_snapshot` | account, as_of date, amount_minor, currency, source, import_batch, provenance |
| `fx_rate` | date, base, quote, rate (scaled), source |
| `import_batch` | file hash, parser version, status (preview, committed), created at |
| `audit_event` | append-only: actor, action, target, timestamp |

Assets and liabilities are account types, valued through snapshots. Later tables: `bank_transaction` and `category_rule` (imported payments and how a payee is categorised), `mortgage`, `mortgage_term`, `mortgage_overpayment`, `savings_term`, `security_price`, `position`, `scheduled_flow`, `flow_owner`, `flow_entry`, `forecast_assumption`, `savings_goal`, `planner_buffer`, `planner_item`, `month_close`, plus `user_account`, `session_token` and `app_meta`. Postings and transfers as ledger entries are still to come.

Snapshot uniqueness: one value per (account, as_of date, source). Re-importing the same file changes nothing.

## Reporting module

All dashboard numbers come from `reporting`. The frontend formats values and never recomputes totals. Unit tests on `reporting` are the source of truth.

Dashboard screens, each fed by `reporting` and the domain endpoints:

- Overview (`/`): net worth hero (Net worth / Assets and owed, 6M / 1Y / All), where last month went (compact Sankey), by person, coming up (planner), close the month, spending against a usual month, biggest accounts. `/reports/overview`, `/reports/flow`, `/reports/spending`, `/planner`, `/close/status`.
- Money flow (`/flow`): every drill-down level has an address (`period`, `end`, `node`, `payee`, `view`). `/reports/flow`, `/reports/flow/focus`, `/reports/flow/detail`.
- Inbox, close the month (`/inbox`): statements, what is new, balances to type, the month in one line. `/inbox/preview|commit`, `/checkin`, `/close`.
- Accounts (`/accounts`) and one page per account (`/accounts/:id`, tabs Activity, Repayment, Holdings, Balances, Details).
- Markets (`/markets`): shares, RSU packages and cash in other currencies. `/markets`.
- Transactions and Spending (`/transactions`, `/transactions/spending`), Cash plan (`/cash-plan`), Plan (`/plan`: Forecast, Goals, Scheduled money), Settings (`/settings/:section`), More (phones).
- The person switch (`?view=household|member:<id>`) applies to Overview, Money flow, Accounts, Transactions and Spending.
- Every chart has a table fallback; demo, estimated, stale and partial-month states are shown where they apply.

## Ingestion pipeline (from Phase 2)

Source → Extraction → Normalisation → Validation → Deduplication → Reconciliation → Ledger.
Every row keeps provenance. Imports are idempotent. Failed validation goes to a review screen, never silently accepted.

## MVP acceptance criteria

1. The household net-worth total equals the sum of per-account balances, each counted once. Property-based tests show personal views sum to the household total for shares that sum to 100%.
2. No floats in monetary paths. A test fails if one enters.
3. Re-importing the same CSV changes nothing. Overlapping CSVs add only new snapshots.
4. A historical net-worth figure does not change when today's FX rates change.
5. Import preview shows every row before commit. Rows failing validation block commit until reviewed.
6. Backup then restore on a clean directory reproduces identical balances.
7. No sensitive values in logs. Secret scanning and dependency auditing run in CI or a local script.
8. Every dashboard chart and KPI comes from the tested reporting module. Two identities hold on seeded and random data: (a) the member views, which are share-weighted, sum exactly to the Household view; (b) the accounts solely owned by each member plus the Joint view (multi-owner accounts at full value) sum exactly to the Household view. Amounts are split by largest remainder so odd minor units never create a rounding gap. (Reworded on 2026-11-29: the original wording, "Individual A + Individual B + Joint = Household", double counted joint accounts.)
9. Each chart has a table fallback, keyboard-reachable tooltips and passes contrast checks in light and dark themes. Demo data is always labelled.
