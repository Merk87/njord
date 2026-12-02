# ADR 0008: Sync strategy: file-first connectors, no aggregator

Status: **accepted 2026-11-29** (research the same day). File uploads for everything; the resellers below were not pursued. The reseller section is kept as the record of what was checked.

Evidence labels: **V** read at a primary source; **SEC** secondary source or search snippet only; **UNVERIFIED** not confirmed.

## Context
Enable Banking offered no UK option to the author's account (the API showed no GB banks and the Production activation flow had no UK choice) although its website lists Barclays UK (ADR 0004). Three further research passes looked for (1) UK aggregators usable by a private individual, (2) direct bank and community routes, (3) what each institution lets a customer export or receive.

## Findings
- **No aggregator documents a self-serve route for a UK individual to reach live data on their own accounts.**
  - GoCardless Bank Account Data: "New signups… currently disabled" (V, undated).
  - Yapily: needs your own TPP licence or Yapily Connect plus sales (V).
  - Tink: enterprise, business verification (V).
  - TrueLayer: sandbox free; live needs contact; a blog says personal projects do not qualify (SEC); production redirects must be HTTPS (V).
  - Plaid UK: pricing page shows a Free plan, billing docs say UK/EU has only custom plans (conflict); production redirects must be HTTPS (V).
  - Salt Edge is a business product (V, terms last revised 2023-09-14 and current docs read in full). Section 9.1 lets individuals sign up "for testing purposes only"; a Test status with real banks is granted at Salt Edge's "sole discretion", lasts generally up to 90 days and then reverts to Pending (fake banks only); Live needs a written agreement with a legal entity (9.4). The docs ask for "Company Information" to leave Pending, and the partner-programme form asks for a business email and company name.
  - Bank coverage (which of Barclays, Lloyds, Revolut, ISA, pension, mortgage) could not be verified for any aggregator.
- **Big-bank APIs (Barclays, Lloyds, Halifax)** are regulated-TPP only; no route for an individual was found (SEC).
- **Monzo** has an official developer API limited to your own account (V). Full history is available only in the first 5 minutes after authentication, then 90 days (V). Access tokens last 6 hours; refresh tokens need a confidential client (V). Periodic re-approval is reported by one community project (SEC). It does not document investments or savings.
- **Starling** offers personal access tokens (V). Not needed by this household unless an account is added.
- **Revolut** has no public API for personal accounts (V for Business-only API). Personal statements are PDF or Excel per currency (SEC).
- **Exports:** Monzo CSV/QIF/PDF (V); Yonder CSV and PDF per bill (V); Lloyds/Halifax 12-month "Midata Export" (SEC, format unverified); Barclays PDF (V), CSV/OFX/QIF only claimed by forums; Investec, Aviva, Halifax mortgage: PDF (SEC); Moneybox: in-app statement that can be emailed to yourself on demand (SEC). No provider publishes column headers; only community sources give Monzo and Lloyds headers (SEC).
- **Halifax's app and online banking are being replaced by Lloyds' (SEC: a MoneySavingExpert article and a Token.io bulletin give 31 October 2026), so treat Halifax and Lloyds as one export family and expect format changes.**
- **Rules:** the Payment Services Regulations 2017 treat account information services as regulated only when carried out as a regular occupation or business (V). Reading your own accounts with a personal tool is **our interpretation** of being outside that, not a statement found in a primary source. Using a bank's own app or export on your own account needs no authorisation (common-sense reading, not a quoted rule).
- **Scraping:** community scrapers exist (a Halifax share-dealing SDK, a stale Aviva extractor). Lloyds' internet banking agreement says to keep security details secret (SEC). **Not used.**

## Decision
1. **File-first.** Build a generic CSV/statement import framework with one profile per provider, a stored file hash, row provenance and a preview, as already done for balance snapshots. Every institution is covered this way, so the platform works if every integration disappears.
2. **Scope: what a UK household typically holds.** Current accounts and a joint account at a high-street bank, mortgages, a credit card with a monthly statement, savings pots and ISAs, a multi-currency account, pensions, shares and employer equity. Anything with no export is a dated balance snapshot.
3. **Order of providers** by value and by whether a real file is available: Barclays (three current accounts, most transactions), Yonder (real header known), then Revolut, Lloyds mortgage, Moneybox, Zopa and the Barclays mortgage. A provider is built only from a real sample file or header that the user has seen (never real data in Git). Anything without a usable export stays a dated balance snapshot (already supported).
4. **No aggregator and no reseller.** Big aggregators are out for an individual (Enable Banking included; Plaid UK, TrueLayer and Tink are business-gated or unresolved), and the two individual-facing resellers were not pursued (see below). Salt Edge's individual allowance is a discretionary, temporary test account, not a data feed. Revisit only if a provider explicitly offers personal use.
5. **No scraping and no credentials stored for banks.**

## Consequences
- Some monthly manual exports remain. Mitigation: a single upload screen that detects the provider from the header.
- Parsers must be written from real exported files; contributors share one redacted header row per institution (never real data).

## Individual-facing resellers (second research round, 2026-11-29; not pursued)
Evidence labels as above. These run on someone else's FCA-authorised licence, so their existence depends on that provider and their own terms.
- **Endute Connect** (https://endute.com/connect): "for accessing your own accounts for your own purposes, such as dashboards or budgeting tools" (V). Operated by Elision Ltd as "agent of Finexer Ltd", FCA-authorised for account information (V, own blog). API with documented limits (120 requests/minute, 50,000/day). 3.99 GBP/month for 5 accounts, 0.50 each after. Sandbox open to anyone. UK bank list **not readable**; legal terms page returned 404; data syncs hourly; personal-use licence only.
- **BankSync** (https://banksync.io/uk/open-banking-api): "sign up as an individual" (V). Runs through Salt Edge Limited (FCA AISP, FRN 822499) and holds no licence of its own (V). Read-only API key and MCP server, only for accounts you own. UK banks listed: Barclays, HSBC, Lloyds, NatWest, Monzo, Starling, Santander, Nationwide, Halifax, TSB (V, marketing page). 7 USD/month for 5 connections, 10 requests/minute, 14-day trial. Consent 180 days (as stated by BankSync); each read covers up to 60 days of history.
- **Emma Pro** (consumer app, 9.99 GBP/month): automatic Live Export to Google Sheets (V help page); Open Banking for most UK banks, no ISA/pension/mortgage feeds, **Yonder unsupported**; licence over user data, shares with credit bureaus, US transfers (V terms/privacy). No API.
- **open-banking.io** (3 EUR/month): an Enable Banking reseller; UK coverage unconfirmed, likely EU-only.
- **YNAB** (JSON API with personal token, USD pricing): UK bank coverage unconfirmed.
- Closed or unusable: Moneyhub consumer app, Money Dashboard, Yolt, Lunch Money for UK banks, Copilot. Monzo's "connected banks" cannot export other banks' data (community report).

What must be verified (and can only be verified by trying) before committing money or linking accounts: the real bank list including Barclays Premier and joint accounts and Revolut currency pots; which product types appear (ISA, credit card, Yonder); the full legal terms of the reseller; what data the reseller stores and for how long; whether the free sandbox or trial exposes live data for a user's own accounts.
