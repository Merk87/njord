# Roadmap

Phases are ordered by value and risk. Scope inside a phase may change; the order changes only through an ADR.

## Phase 0 — Research and architecture (done)
Research, ADRs, threat model, data model, roadmap and backlog. Output: this documentation. Exit criterion: the maintainers approve the docs.

## Phase 1 — Foundation and net worth (the MVP)
- Backend and frontend scaffolding, SQLite, Alembic, automated tests, local dev workflow.
- Local authentication (Argon2id, sessions, CSRF), audit log.
- Household members, institutions, accounts, ownership shares.
- Balance snapshots: manual entry and CSV import with preview and idempotent commit.
- Stored FX rates, GBP reporting.
- Overview dashboard with charts: net worth over time, assets versus liabilities, allocation by account type, liquid versus illiquid, currency exposure, per-account table; Individual A/B, Joint and Household views.
- JSON/CSV export, encrypted backup and tested restore.
- Synthetic seed data.

Acceptance criteria are in `docs/architecture/overview.md`.

## Phase 2 — Transactions and manual imports (first slice built 2026-11-30)
**Built:** Yonder and Barclays CSV import as transactions (preview, idempotent, row-level exclude), spending and income by month and category, monthly balance check-in, mortgage calculator (daily interest, overpayments, drift), scheduled flows including income in no account, forecast and savings goals (pulled forward from Phases 4 and 5).
**Added 2026-11-30:** fixed-rate savings and cash ISA terms (AER, fixed-until date) used by the forecast; Barclays monthly statement PDFs and Barclays/Lloyds mortgage PDFs (`pdfminer.six`), a month-end interest basis for Lloyds, and `load-files` for bulk loading a folder from a manifest.
**Added 2026-12-01:** category rules and suggestions (a payee keeps its category), Revolut statement PDFs (GBP and USD), the Inbox (drop statements, type the balances no file gives, close the month; it replaces the monthly check-in), Money flow with a drill-down to single payments, and own transfers left out of income and spending.
**Still to do:** double-entry postings, transfer reconciliation as ledger entries (reports already leave own transfers out), other bank profiles, Yonder PDF validation.

Original scope: Double-entry postings, transactions, CSV imports per institution, Yonder CSV import with PDF summary validation, import review, deduplication, categorisation rules, transfer reconciliation, spending and cash-flow reports.

## Phase 3 — Automated integrations (parked)
Decision: statements are uploaded by hand; no aggregator or reseller (ADR 0008). This phase stays empty unless the maintainers revisit it. Possible small items: a "files due this month" reminder per account, and email ingestion only if it adds data the CSV and PDF do not.

## Phase 4 — Wealth depth
Investments, pensions, property and mortgage tracking (interest versus principal), employer equity,
**mortgage calculator (built): the user enters monthly balance, payment, rate and optional manual overpayments; Njord computes interest, principal and the schedule, and shows drift against the entered balance**, ISA allowances per person per tax year, multi-currency depth.
**Built:** Markets: share holdings valued from daily closing prices, employer RSU packages (vested counted in net worth, unvested shown apart) and cash in other currencies at that day's rate.

## Phase 5 — Financial intelligence
Budgets, goals, recurring payment and subscription detection, tax-year reporting.
**Built:** savings goals, the forecast with a range, and the Cash plan: recurring payments and incomes found in each current account's history, a day-by-day balance against its buffer, and the move to make if it would dip below.

**Forecasting and savings planning.** Project net worth and cash forward from the data Njord already holds: scheduled contributions (for example a standing order of 300 GBP a month into a savings pot), mortgage amortisation, and average income and spending from the imported transactions. Savings goals with a target amount and date ("what must I put aside each month?"), and what-if scenarios (change a contribution, an overpayment or a rate). Rules: deterministic integer arithmetic like the rest of the maths, every assumption shown and editable, no returns promised, and a forecast is always labelled as a projection, never as a balance. Design before building (brainstorm and ADR).

## Phase 6 — Production deployment
Docker production config, VPS hardening, private networking, secret management, backup and restore testing, security review, readiness checklist.
