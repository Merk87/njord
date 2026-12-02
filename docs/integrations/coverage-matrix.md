# Institution coverage

Njord is file-first (ADR 0008): every institution enters through a statement or export that the user downloads and uploads. This page records what each importer reads and what was learned about live data providers. **Verified** means seen at a primary source. **Unverified** means not confirmed. Do not build a connector on an unverified cell.

## What Njord imports today

| Institution or product | Route | What is read | Notes |
|---|---|---|---|
| Barclays current accounts | CSV export and monthly statement PDF | Transactions; the PDF also gives every printed balance, which is checked against the rows | The CSV has no balance column and no transaction id, so a de-duplication key is derived (date, amount, memo, occurrence order). One export can mix accounts: choose the file's account at import. Loading a CSV over a PDF for the same weeks would double count (the preview warns). |
| Yonder credit card | CSV export | Transactions | No running balance, so the monthly bill is entered by hand. |
| Revolut (GBP, USD) | Statement PDF with one section per currency | Transactions; each section is checked against its opening and closing balance | Choose the currency at import. |
| Mortgages (Barclays and Lloyds layouts) | Mortgage summary PDF, or typed by hand | Balance history, rate, payment | Interest convention differs per lender (daily, or daily and capitalised at month end); both are modelled. |
| Savings, ISAs, pensions, property | Typed by hand (Inbox, step 3: the month-end balances) or balance CSV | Dated balance snapshots | |
| Shares | Typed by hand (lots, RSU vesting schedules) plus public closing prices | Positions and prices | See the README for the price service and its limits. |

Anything without a usable export stays a dated balance snapshot. Parsers are written from real exported files that the user has seen, but real data never enters the repository: tests build synthetic CSVs and PDFs (`apps/core/tests/pdf_helpers.py`).

## Provider research (summary)

Live aggregation was evaluated and rejected for a private UK household (see ADR 0004 and ADR 0008).

### Enable Banking (open banking, read-only account information)
| Fact | Status |
|---|---|
| Restricted production mode: personal use, linked accounts only | Verified (terms, docs) |
| Business or professional use forbidden | Verified (terms) |
| Account types in the API | CACC, CARD, CASH, LOAN, OTHR, SVGS. No ISA, investment, pension or mortgage type (verified) |
| UK listed on the markets page | **No** (verified absence). A sandbox application returned no GB banks, and an activation attempt offered no UK option, although the provider's website lists a UK Barclays entity. Unreconciled; not usable for UK banks with a personal account in the author's testing. |
| Redirect URL scheme | `http://localhost` is rejected, so HTTPS is required |
| Consent and reconfirmation | Bank-specific, often 180 days; UK about every 90 days |

### Gmail API
| Fact | Status |
|---|---|
| Narrowest scope that reads bodies: `gmail.readonly` | Verified |
| It grants the whole mailbox; no per-sender token | Verified |
| Restricted scope; verification involves a security assessment for broad distribution | Verified |
| Testing mode: authorisation expires after 7 days | Verified |

### Other routes checked
No aggregator documents a self-serve route for a UK individual to reach live data on their own accounts (details and evidence labels in ADR 0008). Individual-facing resellers exist but run on someone else's licence and were not adopted.

## Earlier institution research (reference)
| Institution | Preferred route | Status |
|---|---|---|
| Monzo | Own-account API, or CSV/QIF/PDF export | Official API covers your own account only, with a short full-history window (verified) |
| Lloyds / Halifax | 12-month export, PDF | Formats may change with the app merger (secondary source) |
| Revolut (personal) | PDF/Excel per currency | No public API for personal accounts (verified) |
| Investec, Moneybox, pension providers | PDF or in-app statements | Manual snapshots |
