# Backlog

Priority: P1 next, P2 soon, P3 later. This file lists what is not done or has known limits. What is built is described in `README.md` and `ROADMAP.md`. All examples are synthetic.

## Import and data entry
- **P1** A statement is checked against the bank account it names only once the Njord account has one: the first statement or file imported into an account sets it. Importing someone else's statement as the very first one would pass. Idea: ask to confirm the account number shown in the file on that first import.
- **P2** Transfers between own accounts appear on both sides. The spending report already leaves out a transfer when the same amount leaves one account and arrives in another within four days, and payments to a household member by name; full transfer reconciliation does not exist yet.
- **P2** The CSV export holds only balance snapshots (the JSON export and the encrypted backup hold every table except sign-ins and sessions).
- **P2** Spending report counts only transactions in the reporting currency (it says how many were left out).
- **P2** Flows are monthly, quarterly or annual only; there is no weekly or four-weekly frequency. Forecast is household-only and contribution-based.
- **P3** Overpayment option "lower the payment instead of shortening the term".
- **Done** Importer builder for CSV: Njord reads any bank's CSV once a person confirms which column is which (stored as an import format, shown with the file's own running balance as proof). See the README, "Importing statements".
- **P3** Importer builder for PDF: the same for a bank's PDF statement. Later, per bank, from a real sample; it needs its own declarative profile (never executable code, because statements are untrusted input) and a live preview with the statement's own balance check.
- **P2** Two people's Revolut statements share the bank reference "Revolut GBP", so a second person's first Revolut GBP statement goes to the first person's Revolut account by itself instead of asking. It was already so before any-bank CSV; to fix later.
- **P2** A second person's first file of a saved format that names no account (Sam's first Harbour CSV, after only Alex's) goes to the first person's account by itself, said on its card ("Njord chose this because …", with "Not this account?"). Better: ask when the evidence is against it: the file's dates overlap the payments that format already brought to the account but none of its rows is a duplicate, or its running balances contradict the balances stored for those days.
- **P2** Some card exports give the balance owed as a negative number. "Card or loan" (`balance_owed`) mixes two things, what kind of account it is and which sign the balance column uses, so such a file's balances do not add up and none are recorded. Split them: the kind, and "the balance is negative when owed".
- **P2** Undoing an older import removes the balances it recorded, including a day a later overlapping file also gave (common for consecutive PDF statements: one month's closing balance is the next month's opening one). That day's balance is gone until the later file is imported again.
- **P3** A saved import format cannot be edited: a wrong one is deleted and mapped again, and what it imported is undone from the account's imports list. A file mixing currencies, or whose column names are not in its first ten lines, is not read.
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
- **P2** The Content-Security-Policy allows inline styles (the charting library sets styles on SVG elements at run time). Scripts are `'self'` only.
- **P2** Multipart uploads are parsed by the framework before the handler's own size check; the request-size middleware bounds this (64 MB uploads, 1 MB JSON), but a streaming parser with per-file limits would be tighter.
- **P3** Run PDF parsing in a separate low-privilege process with CPU and memory limits (today it runs in-process with caps on pages, text, decompressed size and time).
- **P3** Optional, explicitly enabled AI categorisation with clear controls over what leaves Njord.

## Out of scope on purpose
Live bank aggregation and screen scraping (ADR 0008), payment initiation, company accounting, multi-tenant hosting.

## Dashboard redesign follow-ups
- **P2** Transactions has no person filter on the server: the person switch narrows the newest page in the browser and says so. Add `view=` (or `member_id=`) to `GET /transactions`.
- **P2** Totals the redesign shows as counts because the browser must not add money: per-person and per-institution totals on Accounts, "£4,612 a month out" on Scheduled money, the four "What it is made of" buckets. Add them to `reporting` if wanted.
- **P2** Overpayment allowance ("of £19,040 allowed") and ISA allowance used this tax year: no data yet.
- **P2** Removing the demo household from the browser: no endpoint yet (people, sign-ins and passwords are managed in Settings).
- **P3** Search is plain matching (v1); natural-language questions ("Food this year") are out of scope.
- **P3** "Share with Sam" on the month summary (left out in v1).
- **P3** No automated axe run: the dashboard has no axe dependency. Accessibility is covered by role/name tests, keyboard tests and a manual pass.
