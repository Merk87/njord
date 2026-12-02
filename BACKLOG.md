# Backlog

Priority: P1 next, P2 soon, P3 later. This file lists what is not done or has known limits. What is built is described in `README.md` and `ROADMAP.md`. All examples are synthetic.

## Import and data entry
- **P1** A statement PDF is not checked against the Njord account it is imported into (the CSV choice only offers the accounts inside the file). Importing one person's statement into the wrong account would pass. Idea: remember the sort code and number on first import and refuse a different one.
- **P2** Transfers between own accounts appear on both sides. The spending report already leaves out a transfer when the same amount leaves one account and arrives in another within four days, and payments to a household member by name; full transfer reconciliation does not exist yet.
- **P2** JSON/CSV export does not include mortgages, flows, goals, assumptions, transactions or share lots (the encrypted backup copies the whole database and does include them).
- **P2** Spending report counts only transactions in the reporting currency (it says how many were left out).
- **P2** Flows are monthly, quarterly or annual only; there is no weekly or four-weekly frequency. Forecast is household-only and contribution-based.
- **P3** Overpayment option "lower the payment instead of shortening the term".
- **P3** Importer builder: give it a sample PDF or CSV from any bank and it proposes a declarative profile (never executable code, because statements are untrusted input), with a live preview of the parsed rows and the statement's own balance check as proof. Needs a second real-world format family to justify the abstraction.
- **P3** A "files due this month" reminder per account.

## Money and reporting
- **P2** An account that is missing an exchange rate is never flagged stale.
- **P2** In a member view, "change vs previous month" is blank if that member had no counted accounts last month, even though the household figure moved.
- **P2** Ownership shares are not dated: changing shares or re-closing an account at an earlier date rewrites past figures. Snapshots dated after an account's close date are accepted and then ignored.
- **P2** Period locks so closed periods cannot change silently.
- **P2** Savings: tax on interest is not modelled; the day interest is credited is not modelled; the ISA allowance per person per tax year is not tracked.
- **P2** Markets: no realised gain on sales, no tax withholding on vests, no dividends, one exchange per ticker.
- **P3** Posting an identical snapshot again returns 201 and writes an audit event.
- **P3** `fx_rate_as_of` prefers an inverse rate when it is newer than the direct one.

## Security and operations
See `security/THREAT_MODEL.md` for the model and `security/HARDENING.md` for deployment requirements.
- **P1** Before any non-local deployment (Phase 6): HTTPS with `NJORD_COOKIE_SECURE=true`, a restricted `NJORD_ALLOWED_HOSTS`, a reverse proxy that passes the client address (the login rate limiter keys on it), MFA, off-site encrypted backups.
- **P2** Rate limiting is in memory and per process: it resets on restart. Fine for one local process.
- **P2** Sessions have a fixed lifetime (default 12 hours) and no "sign out everywhere" button.
- **P2** No password change screen: change it with the CLI (create a new user) until one exists.
- **P2** The Content-Security-Policy allows inline styles (the charting library sets styles on SVG elements at run time). Scripts are `'self'` only.
- **P2** Multipart uploads are parsed by the framework before the handler's own size check; the request-size middleware bounds this (64 MB uploads, 1 MB JSON), but a streaming parser with per-file limits would be tighter.
- **P3** Run PDF parsing in a separate low-privilege process with CPU and memory limits (today it runs in-process with caps on pages, text, decompressed size and time).
- **P3** Optional, explicitly enabled AI categorisation with clear controls over what leaves Njord.

## Out of scope on purpose
Live bank aggregation and screen scraping (ADR 0008), payment initiation, company accounting, multi-tenant hosting.

- **Money flow zoom** (superseded by the Money flow page): selecting a node or a flow band (click, or Enter/Space from the keyboard) redraws just that part of the diagram one level deeper: a source shows the groups and categories its money reached; a group shows who fed it, its categories and the payees behind each; a category shows its share of everything before it and its payees. A trail above the chart ("All money > Everyday spending > Groceries") leads back, and under the redrawn flow come the categories, payees and payments (newest 50, with the true total). Smaller payees fold into "Other payees". Sources are attributed proportionally, like the main chart, so every node still passes on exactly what it takes in. Changing the period returns to the whole flow. `GET /api/reports/flow/focus` and `GET /api/reports/flow/detail`.

## Dashboard redesign follow-ups
- **P2** Transactions has no person filter on the server: the person switch narrows the newest page in the browser and says so. Add `view=` (or `member_id=`) to `GET /transactions`.
- **P2** Totals the redesign shows as counts because the browser must not add money: per-person and per-institution totals on Accounts, "£4,612 a month out" on Scheduled money, the four "What it is made of" buckets. Add them to `reporting` if wanted.
- **P2** Overpayment allowance ("of £19,040 allowed") and ISA allowance used this tax year: no data yet.
- **P2** "Add a person", password change and loading or removing the demo household from the browser: no endpoints yet.
- **P3** Search is plain matching (v1); natural-language questions ("Food this year") are out of scope.
- **P3** "Share with Sam" on the month summary (left out in v1).
- **P3** No automated axe run: the dashboard has no axe dependency. Accessibility is covered by role/name tests, keyboard tests and a manual pass.
