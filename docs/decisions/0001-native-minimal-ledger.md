# ADR 0001: Native minimal double-entry ledger

Status: accepted (owner, 2026-11-29)

## Context
We considered building on an existing engine, integrating one through its API, or writing our own ledger. Research (GitHub and project docs, 2026-11-29) found that no surveyed project combines joint ownership percentages, stored FX history, UK tax-year awareness and idempotent provenance.

- Actual Budget (MIT): envelope budgeting, no native multi-currency, Node library API rather than REST.
- Firefly III (AGPL-3.0): double-entry, but converts to a base currency only with manual rate history; one maintainer; PHP.
- Wealthfolio (AGPL-3.0): strong on holdings; no ownership model or UK concepts documented; paid bank connect.
- Ghostfolio (AGPL-3.0): portfolio only; two critical advisories in 2026.
- Sure (AGPL-3.0): Ruby on Rails; ownership model unverified.
- Beancount/Fava, hledger: good plain-text accounting, no import review, provenance or API.

## Decision
Build a native, minimal double-entry ledger in Python (FastAPI, SQLAlchemy 2, SQLite). Use other projects as references, not dependencies.

## Alternatives rejected
- **Firefly III via API plus sidecar**: faster ledger and importer, but PHP, a single maintainer and ownership split into a second data model.
- **Beancount plus UI**: strong accounting, but we would still build import review, provenance and ownership.

## Consequences
- We own the model, so ownership shares, FX history and provenance fit exactly.
- We carry import and reconciliation maintenance ourselves. Mitigation: keep the MVP to snapshots, and add transactions in Phase 2 with bank-specific logic isolated per connector.
- The ledger is minimal in the MVP (snapshots only). Postings arrive in Phase 2.
