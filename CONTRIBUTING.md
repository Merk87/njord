# Contributing

Thanks for looking. Njord is a small project for private household finance, so a few rules matter more than usual.

## The one rule: synthetic data only

**Never put real financial or personal data in a commit, an issue, a pull request, a screenshot or a test.** That means no real statements (PDF or CSV), balances, transactions, payee names that identify you, sort codes, account or card numbers, email addresses, employer names, property addresses, tokens or keys, and no databases (`*.db`).

- Tests build their own data: see `apps/core/tests/pdf_helpers.py` for synthetic PDFs and the sample values already used (sort code `11-22-33`, account `12345678`, members "Alex" and "Sam").
- If a bank's format is not supported, describe it with a **redacted header row** or a hand-made file with invented rows, never a real export.
- Screenshots must come from `seed-demo` data.
- `scripts/scan_secrets.py` (run by `scripts/check.sh`) blocks the common shapes. Put your own names, addresses and employers, one per line, in a git-ignored `.njord-private-terms` file at the repository root and the scan will block those too.

## Ground rules

- No floating point for money: integer minor units plus an ISO 4217 code. Tests enforce it.
- Read-only banking only. No payment initiation, no scraping, no undocumented bank APIs.
- No custom cryptography. Use maintained libraries.
- No sensitive values in logs, error messages or the audit log.
- UK English in documentation and interface text. Dates are ISO 8601 in storage.
- Dependencies must be compatible with AGPL-3.0 (no GPL-2.0-only). State the licence of anything you add and update `THIRD_PARTY_NOTICES.md`.
- Read [`CLAUDE.md`](CLAUDE.md) (conventions) and [`docs/decisions/`](docs/decisions/) before changing architecture. Do not add abstractions for hypothetical future providers: add a second implementation first, then extract.

## Workflow

1. Open an issue first for anything larger than a small fix, so effort is not wasted.
2. Keep changes small and reviewable. Write the test first where behaviour changes.
3. Run everything before you open a pull request:
   ```bash
   scripts/check.sh
   ```
   It runs ruff, pytest, `pip-audit`, the TypeScript check, vitest, `pnpm audit` and the secret scan.
4. A pull request must say what changed and why, and confirm that it contains no real data.

## Security-relevant changes

Every new state-changing route needs the `csrf_protected` dependency (a test fails otherwise) and a test that it refuses a request without the token. New outbound requests go through `njord/outbound.py` with a pinned address. New parsers of uploaded files must treat the file as hostile: size, page and time limits, and a plain error on any failure. See [`security/`](security/).

## Licence of contributions

By contributing you agree that your contribution is licensed under AGPL-3.0-only, the licence of the project (see `LICENSE` and ADR 0006).

## Reporting security problems

Not in a public issue: see [`SECURITY.md`](SECURITY.md).
