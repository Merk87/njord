# Njord — engineering conventions

Persistent context for anyone (human or coding agent) working in this repo. Read `docs/architecture/overview.md` and `docs/decisions/` before changing architecture.

## Hard rules

- **Never commit or push without explicit authorisation from the owner.**
- **Never put real financial data in Git**: statements, CSV exports, databases, tokens, keys, account numbers. Use synthetic data. Real fixtures live outside the repo.
- **No floating point for money.** Amounts are integer minor units plus an ISO 4217 currency code. FX rates are scaled integers or decimal strings. Never use `float` or SQLAlchemy `Numeric` for monetary values (SQLite stores it as float).
- **No custom cryptography.** Use maintained libraries (Argon2id for passwords; an audited AEAD library for encryption).
- **Read-only banking only.** Never request payment-initiation permissions. Never scrape banking apps or use undocumented private APIs.
- **No sensitive values in logs**, including amounts, account numbers, tokens and email content.
- **Do not deploy anything remotely** until Phase 6 is explicitly started. One exception, agreed by the owner: the static demo (synthetic data, no backend) is published on GitHub Pages with the landing page (`scripts/build_demo.sh`, `.github/workflows/pages.yml`). The app itself is not deployed anywhere until Phase 6.
- **Licence: AGPL-3.0-only** (ADR 0006). Dependencies must be AGPL-compatible. GPL-2.0-only is not. Check a dependency's exact licence before adding it.

## Approved decisions

See `docs/decisions/`. Summary:

1. Native minimal double-entry ledger (no Firefly III, Beancount or other engine as a dependency).
2. MVP is net worth first, with no live bank connections.
3. Ownership is per-account/asset shares in basis points (default 50/50, overridable). No per-transaction splits.
4. Modular monolith: FastAPI, SQLAlchemy 2, Alembic, SQLite (WAL, foreign keys on). Keep types portable.
5. Dashboard numbers are computed in the backend `reporting` module. The frontend only formats.

## Conventions

- UK English in docs and UI copy. Dates are ISO 8601 in storage. GBP is the default reporting currency. The UK tax year runs 6 April to 5 April.
- Historical reports use the FX rate stored for that date, never today's rate.
- Imports are idempotent and keep provenance (source file hash, parser version, row key).
- Uncertain matches are never merged silently. They go to a review screen.
- Email and PDF content is untrusted input.
- Keep changes small and reviewable. Run the relevant tests after each milestone. Add the directories a phase needs when it needs them, not before.
- Do not add abstractions for hypothetical future providers. Add a second implementation first, then extract.
- Dashboard UI follows the Corriente design system (`docs/design/corriente.md`, ADR 0009). Use its tokens, never raw colours, radii or font families; the `corriente` skill in `.claude/skills/` has the short version.

## Testing

- `pytest` for the backend (money arithmetic and reporting tests first, including property-based tests for ownership shares).
- `vitest` for the frontend.
- Automated tests and development use synthetic data only.

## Where things live (as they are created)

- `apps/core/` backend, `apps/dashboard/` frontend, `apps/desktop/` the desktop app (Tauri, bundling the backend), `docs/` documentation, `security/` threat model and hardening.
