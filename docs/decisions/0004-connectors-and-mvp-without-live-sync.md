# ADR 0004: MVP without live bank sync; connector order

Status: accepted (2026-11-29). Its connector plan is superseded by ADR 0008 (statements are uploaded by hand; no aggregator); the MVP scope still stands.

## Context
Enable Banking's restricted production mode is free for personal use with linked accounts only, but UK coverage could not be verified. Its markets page does not list the UK. Changelogs show Barclays (March 2026) and the NatWest/HSBC group (February 2026). Lloyds, Halifax, Monzo, Investec, Moneybox, Aviva and Yonder were not seen. Its account-type enum has no ISA, investment, pension or mortgage type. Terms forbid business or professional use. **Verified on 2026-11-29 with a sandbox application: `GET /aspsps?country=GB` returns an empty list** (DE returns 670 banks, FI 7, ES 4), so no UK bank is reachable with that sandbox application (the full list, 827 banks, covers 29 EEA countries and no GB, with or without filters). **However, Enable Banking's own website lists Barclays Bank UK PLC (AISP; Production and Sandbox environments; Business and Personal usage; seen on its website, 2026-11-29).** The two observations are unreconciled. A Production (restricted-mode) application may expose UK banks; this is untested. UK reconfirmation is about every 90 days.

Gmail's narrowest scope that can read bodies, `gmail.readonly`, grants the whole mailbox. Google cannot restrict a token to one sender. It is a restricted scope, and Testing mode expires authorisations after 7 days. Yonder's in-app CSV and PDF exports are verified. The monthly statement email is verified to carry the statement period, total bill, minimum payment and due date (2026-11-29), but no transactions. The CSV has no transaction ID and no running balance, so it cannot validate itself against a closing balance.

## Decision
- The MVP has no live bank connections. Data enters through manual balance entry and CSV import.
- **Enable Banking is not usable for UK banks with a personal account:** the sandbox API listed no GB bank and the activation flow of a Production application offered no UK option (2026-11-29). Its website nonetheless lists Barclays UK, so UK access may be limited to regulated or business customers (unverified). Phase 3 starts with a time-boxed evaluation of UK-capable read-only providers (read-only account information only, never payment initiation), and builds an adapter only if verified coverage, cost and terms for personal use justify it.
- Yonder: transactions from the CSV export; the PDF is used only to validate summary figures. Gmail is deferred until a real Yonder email shows it adds data. If email is ever wanted, forward only Yonder mail to a dedicated mailbox.
- Where an institution is unsupported, fall back to manual import. No scraping, no undocumented APIs.
- Company accounts are not connected through Enable Banking.

## Consequences
- The product works if every integration stops working.
- Coverage is recorded in `docs/integrations/coverage-matrix.md`, each cell marked verified or unverified.
- Connector abstractions are extracted after the second real implementation, not before.
