# Njord

Private, self-hosted personal finance and net-worth tracking for a UK household: one person or several.

Website: [merk87.github.io/njord](https://merk87.github.io/njord/) (the landing page lives in [`site/`](site/README.md)). Live demo: [merk87.github.io/njord/demo](https://merk87.github.io/njord/demo/), a made-up household, read-only.

Njord runs on your own computer. It reads the statements you download from your banks (CSV and PDF), keeps everything in one SQLite file, and shows you what you own, what you owe and where the money goes. It never logs in to a bank and never asks for a bank credential.

> **Status: early, single-household software.** It was built for one real household and is published so others can read, run and adapt it. It is not a hosted service, has no support, and has only been run locally on one machine. Read the [disclaimer](#disclaimer) and [security model](#privacy-and-security-model) before trusting it with real data.

## Who it is for

- A household in the UK, one person or several, who want a joint view of their money while keeping each person's share visible.
- People who are comfortable running Docker (or a Python and Node project) from a terminal and keeping their own backups.
- Not for you if you want automatic bank sync, a mobile app, a company's books, or a hosted product with accounts and support.

## The file-first approach

There are no bank aggregators, open-banking links, screen scraping or stored bank credentials ([ADR 0008](docs/decisions/0008-sync-strategy-file-first.md)). Each month you drop the statements you already receive into Njord's inbox. Anything without a usable export (pensions, ISAs, property) is a dated balance you type in. The app stays useful if every external service disappears.

## Importing statements

Drop every statement you have onto Njord at once. After setup, a household with no accounts lands on **Start with your statements** (`/start`), which is also linked from the empty Overview and Accounts pages. The Inbox uses the same cards every month. Each file gets a card that says what Njord read, which account it would go to and what it would add. No payments are added until you press Import, and files that cannot be read are left out without blocking the rest.

- **A statement from an account Njord does not have yet.** The card offers **Create this account**, with the bank, type, currency and name filled in from the file (you choose who owns it), or **It's one I have**, to choose an existing account. Where the file carries the bank's own account number, Njord remembers it, so the next statement finds the account by itself. For files that name no account, see **Whose statement is this?** below.
- **A CSV from a bank Njord has never seen.** Barclays and Yonder CSVs are read as they are. For any other bank, press **Show Njord the columns**: Njord guesses which column is the date, the description and the amount (one signed column, paid in and paid out, or an amount with a direction), shows the first rows as it reads them, and marks the parts it is not sure of. You check it, give the bank's name and save it. If the file has a running balance, Njord uses it as proof: each payment must move the balance to the next row's balance, and any rows that do not add up are listed (a wrong column, sign or decimal mark shows up here). When they all add up, Njord can record each day's closing balance as well (except the newest day, which may be part of a day). The saved format is matched by the file's column names, so the next file from that bank is read without showing the columns again. Formats are listed, and can be deleted, in Settings › Import formats; a format cannot be edited, so a wrong one is deleted and the columns shown again. Njord only reads the file: nothing from a file or a format is ever run as code, and nothing leaves your computer.
- **Whose statement is this?** Some files do not say which bank account they are from: a Revolut statement (it says only "Revolut GBP"), a Yonder CSV, or a CSV with no account column or with one that says only something like "Current" or shows the last four digits. In a household of more than one person, Njord does not give such a file to an account just because it is the only one possible, shares that wording, or received such files before. It asks, once for each file (each currency of a Revolut statement is asked separately): pick one of the accounts offered, any other open account, or create a new one. When only one of the possible accounts has no payment later than the day the file begins, it is marked **Likely**, and still waits for you.
- **Why it sometimes does not ask.** A statement opens where the last one closed. Njord chooses the account when the file's opening balance is not zero and equals the balance that one account had reached just before the file begins (from a balance recorded at most 45 days earlier), the account has had this kind of file before, and every payment it already holds on the days the file covers is in the file. It says so on the card and offers **Not this account?** before you import. If two accounts had reached the same balance, it asks. Files without balances, such as Yonder CSVs, are asked about every time. Adding the oldest month first, and importing it before adding the next, avoids most questions. A household of one person, files that carry a full account number and mortgage summaries are handled as before.
- **Undo an import.** On an account's page, the Imports list shows what each file added, newest first. **Undo** (it asks "Undo this import?") removes that file's payments and balances in one step, and repeats how many before you confirm. The import stays in the list, marked undone, and the same file can be imported again. A file put in the wrong account is undone in one step: unless another file still in that account names the same bank account number, the number the file gave it goes too, so the file asks again which account it is. Njord does not move or change anything already stored: if a file is already in the wrong account, undo it from that account's Imports list and add the file again. Deleting a format does not remove payments already imported with it.

A CSV may be at most 2 MB, 20,000 rows and 200 columns, and one drop at most 100 files. PDFs from banks other than those listed under Statement import cannot be read yet.

## What it does

- **Overview.** Net worth and its change since last month and over 12 months, where last month's money went, each person's share, what is coming up in the bills account, how far the month close has got, spending against a usual month, and the biggest accounts. Household or one person at a time (their own accounts plus their share of joint ones); joint accounts are counted once and the views are tested to add up exactly.
- **Money flow.** A Sankey diagram of where a month's (or a year's) money came from and went, with a drill-down from all money to a group, a category, a payee and its payments. Every level has its own address, works from the keyboard, compares each figure with a usual month, and lets you fix a payment's category in place.
- **Accounts.** Ready money, long term and owed, with what the wealth is made of and what needs a look; one page per account with its activity, balances, details, and a repayment or holdings tab where it applies.
- **Statement import.** Barclays (CSV and monthly statement PDF), Revolut (statement PDF, GBP and USD), Yonder card (CSV), Barclays- and Lloyds-style mortgage summary PDFs, and the CSV from any other bank once you have shown Njord its columns (see [Importing statements](#importing-statements)). Every import shows a preview first, is idempotent (re-importing changes nothing), keeps the file hash and parser version, and checks each statement against its own printed balances.
- **Inbox: close the month.** One guided flow: drop any number of PDFs and CSVs (Njord recognises each one), check what each would add, type the balances no file gives you, then see the month in one line and close it.
- **Spending and categories.** Typical month, monthly in and out, ranked categories and payees, remembered category rules per payee, transfers between your own accounts left out.
- **Cash plan.** Finds recurring bills and incomes in your current accounts and tells you how much to move between accounts, and by when, to cover what is coming.
- **Savings.** Fixed-rate and cash ISA terms (AER, fixed-until date), used by the forecast, with a warning when a fixed rate ends.
- **Mortgages** (on the account's Repayment tab). Daily or month-end interest, rate changes, overpayments, a what-if overpayment, projected balance against the balance you enter, and the end date.
- **Forecast and goals.** Net worth and cash projected from scheduled flows (including income that appears in no account), savings terms, assumed returns and savings goals. Always labelled as a projection.
- **Markets.** Shares and employer RSUs as lots (bought, sold, vested, unvested, whole vesting schedules), valued at daily closing prices, with foreign-currency cash and exchange-rate effects shown separately. One page for everything held, and a Holdings tab on each investment account.
- **Currencies.** Each account has its own currency (changeable while it holds nothing). The general currency every total, the cash plan and Markets are shown in is chosen at setup and can be changed later in Settings > Appearance and currency; Njord then lists the past rates it needs and fetches them only when you ask. Savings goals keep the currency they were made in.
- **Money rules.** All amounts are integer minor units with a currency code, never floating point. Historical reports use the exchange rate stored for that date, never today's.
- **Housekeeping.** Month-end balances for manual accounts (Inbox, step 3), search across accounts, payees and pages, JSON and CSV export, encrypted backup and restore, light, dark or matching the device, an audit log. Every chart has a table view, and the whole app works from the keyboard and on a phone.

## Run it with Docker

The quickest way. You need Docker with Compose.

```bash
git clone https://github.com/Merk87/njord.git && cd njord
docker compose up -d          # builds the image and starts Njord on http://localhost:8090
docker compose logs njord     # the one-time setup code for your first visit
```

Open http://localhost:8090 and follow the four steps: the setup code, the people in your household (any number), your sign-in, and the reporting currency. Everyone else's sign-ins are given later in Settings > Household and people.

- **Your data** lives in the `njord-data` volume: it survives `docker compose down` and rebuilds; `docker compose down -v` deletes it.
- **First run:** while nobody can sign in, Njord prints a one-time setup code in its log; it works once and only until setup is done. Prefer the terminal? `docker compose run --rm njord create-user --username you --member "Your name"` makes a sign-in instead. The general currency is chosen at setup (`NJORD_REPORTING_CURRENCY` is only its default) and can be changed later in Settings.
- **Any command** runs the same way: `docker compose run --rm njord create-user …` for another person, `docker compose run --rm njord backup --out /data/backups/njord.njordbak`, then `docker compose cp njord:/data/backups ./backups` to take the backup off the container.
- **Settings** go in a `.env` beside `compose.yaml`: `NJORD_PORT` (default 8090), `NJORD_FX_AUTO_FETCH` (off by default), `NJORD_REPORTING_CURRENCY`.
- **Update:** `git pull && docker compose up -d --build`.

The container runs as an unprivileged user with a read-only filesystem, no Linux capabilities and its port published on `127.0.0.1` only. It is for your own machine, not a server: read [`security/HARDENING.md`](security/HARDENING.md) before putting Njord anywhere else.

### Open it from other devices at home

One computer runs Njord; phones and laptops on the same Wi-Fi open it in their browser over HTTPS, so passwords, the session and your figures are encrypted on the network. `compose.home.yaml` puts [Caddy](https://caddyserver.com/) in front of Njord, which is then reachable only through Caddy. The settings go in `.env` beside `compose.yaml` (Git ignores it).

**With a name you own (recommended): no warning and nothing to install on any device.** You need a domain whose DNS is at Cloudflare (the free plan is enough).

1. In Cloudflare, add a DNS record: type `A`, name `njord` (for `njord.example.com`), content this computer's address on your network (on a Mac: `ipconfig getifaddr en0`), proxy status **DNS only** (grey cloud). Give the computer a fixed address on your router (a DHCP reservation) so the record stays right.
2. Create an API token: My Profile › API Tokens › Create Token › "Edit zone DNS", with Zone Resources set to that one domain.
3. Put this in `.env`:
   ```bash
   COMPOSE_FILE=compose.yaml:compose.home.yaml
   NJORD_HOST=njord.example.com
   NJORD_TLS=cloudflare
   CLOUDFLARE_API_TOKEN=the-token
   ```
4. With Docker Desktop (macOS, Windows), turn on Settings › Advanced › "Allow privileged port mapping" once (it asks for your password). Without it, ports 80 and 443 answer only on this computer.
5. Run `docker compose up -d --build`, then open `https://njord.example.com` on any device at home, this computer included. The first start takes a minute while Caddy gets the certificate (`docker compose logs caddy` says "certificate obtained successfully").

What it costs: Caddy gets the certificate from Let's Encrypt and renews it about every 60 days, proving the name by writing a TXT record through Cloudflare's API. Only the name travels, never your figures. The name appears in public certificate-transparency logs, and the `A` record publishes a private address that is useless outside your home. Keep `.env` private: the token can change that domain's DNS. If the name does not resolve at home, your router may block private addresses in DNS answers ("DNS rebinding protection"): allow the domain there.

**Without a domain: a local certificate.** Put `COMPOSE_FILE=compose.yaml:compose.home.yaml` and `NJORD_HOST=` this computer's address (e.g. `192.168.1.20`, which is only an example) in `.env`, leave `NJORD_TLS` out (it defaults to `internal`), turn on Docker Desktop's privileged port mapping as in step 4 above, and run `docker compose up -d --build`. Browsers warn about this certificate until each device trusts Caddy's local authority once. Unlike the desktop app's, Caddy's authority is not limited to home addresses, so prefer a name you own. Copy it out with `docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ./njord-home-ca.crt`, then install `njord-home-ca.crt`: on macOS in Keychain Access (set it to Always Trust); on iPhone or iPad open the file, install the profile in Settings, then turn it on in Settings > General > About > Certificate Trust Settings; on Android in Settings > Security > Encryption and credentials > Install a certificate > CA certificate; on Windows double-click it and install it in "Trusted Root Certification Authorities". The authority lives in the `caddy-data` volume and lasts ten years; keep the volume, or every device has to trust a new one.

Good to know:
- The setup code still guards the first run: someone on the Wi-Fi cannot claim Njord without the code from this computer's terminal.
- Ports 80 and 443 are published on every network interface (`NJORD_HTTPS_PORT` and `NJORD_HTTP_PORT` move them). Do not forward them on your router: this is for your home network, not the internet.
- On a laptop, set `NJORD_HOME_BIND` to its home address (the one in the DNS record): the ports are then published on that address only, so on any other network (a café, an office) nothing listens. A firewall rule in front of the domain cannot do this, because the traffic never leaves your network, and behind Docker Desktop Njord cannot filter by device address either (every device arrives from Docker's own gateway).
- With Docker Desktop (macOS, Windows) every device may appear to Njord with the same address, so the sign-in limits count them together.
- If other devices cannot connect, check Docker Desktop's "Allow privileged port mapping" first: without it Docker accepts ports 80 and 443 only from this computer and turns everyone else away (its log says "rejected connection … on fallback listener for loopback"). After turning it on, run `docker compose up -d --force-recreate caddy`. On macOS, Docker also needs System Settings › Privacy & Security › Local Network.
- `https://localhost` works on this computer too, with a local certificate, unless `NJORD_HOME_BIND` limits the ports to the home address.

## The desktop app (in progress)

Njord is becoming an app for macOS and Windows: install it on one computer, set the household up in its window (no terminal, no setup code to find), and add the phones and computers at home. It is not published yet; build it from source on a Mac or a Windows PC (Git Bash):

```bash
scripts/desktop/build.sh   # macOS: Njord.app; Windows: the installer. Unsigned for now.
```

It carries its own Python 3.15 and the dashboard, runs Njord on this computer only (`127.0.0.1`), and keeps running in the menu bar or tray when its window is closed. Its data lives in `~/Library/Application Support/com.github.merk87.njord` (macOS) or `%APPDATA%\com.github.merk87.njord` (Windows). Exchange rates and share prices are fetched only when you ask, unless you switch that on in Settings › Exchange rates.

**Phones and other devices** (Settings). Turn on sharing and Njord also listens with HTTPS on this computer's home address (port 8443), and only on the network where you turned it on: away from home (a laptop in a café) nothing listens. **Add a device** shows a QR code. The phone opens a page on the home network (port 8444, open for ten minutes) that installs Njord's own certificate once, with the steps for iPhone and iPad, Mac and Windows, then opens Njord, where each person signs in as usual. Android does not honour the limits on a certificate installed this way, so Android phones are not offered this step: they will use the Njord app, which is on its way. That certificate can only vouch for home addresses (`192.168.x.x`, `10.x.x.x`, `172.16-31.x.x` and `.local` names), never for another website. On macOS, allow Njord under Privacy & Security › Local Network when asked; on Windows, allow it on private networks. A household member who loses their password gets a new one from the app's sign-in screen, on that computer only.

## Requirements (to run it from source)

- Python 3.15
- Node.js 26 (the current LTS) with corepack, which installs the pnpm version the dashboard names in `apps/dashboard/package.json`: `npm install --global corepack@latest && corepack enable`
- macOS or Linux (developed on macOS)

## Install and run from source

```bash
git clone https://github.com/Merk87/njord.git && cd njord
cp .env.example .env            # optional; defaults work for local use

# one-off: create the environment and the database, then your sign-in
python3.15 -m venv apps/core/.venv
apps/core/.venv/bin/pip install -e 'apps/core[dev]'
apps/core/.venv/bin/python -m njord.cli init-db
scripts/serve.sh                # builds the dashboard and serves API + dashboard on http://localhost:8090
```

The first time, `serve.sh` prints a one-time setup code: open http://localhost:8090 and the setup asks for it, then for your household and your sign-in. From the terminal instead, `apps/core/.venv/bin/python -m njord.cli create-user --username you --member "Your name"` makes a sign-in (it prompts for a password of 12 or more characters), and `seed-demo` fills an empty database with the synthetic demo household. Passwords and backup passphrases are always prompted for, never passed on the command line.

### Try it without your own data

Two synthetic households come with Njord. Use a separate database for either, so your own is never touched (`NJORD_DB_PATH=/tmp/njord-try.db`, then `init-db`):

- **Example statements** in [`apps/core/tests/fixtures/synthetic/demo-household/`](apps/core/tests/fixtures/synthetic/demo-household/README.md): six months of made-up CSV statements and balances for Alex and Sam, loaded with `load-files` exactly as your own files would be. Best for trying the Inbox and the importers.
- **Demo database**: `python -m njord.cli seed-demo` fills an empty database with 24 months of a made-up household, including mortgage terms, holdings, goals and scheduled money. It is flagged as demo in the dashboard.

For both, create the sign-in with `--member Alex` (the households are Alex and Sam).

Other entry points:

| Task | Command |
|---|---|
| Run API and dashboard separately with hot reload (API :8000, dashboard :5173) | `scripts/dev.sh` |
| Fetch missing exchange rates now | `apps/core/.venv/bin/python -m njord.cli fetch-fx` |
| Bulk-import a folder of statements listed in a manifest next to them | `... -m njord.cli load-files --manifest FILE [--dry-run]` |
| Encrypted backup | `... -m njord.cli backup --out FILE` |
| Restore to a new file | `... -m njord.cli restore --from FILE --to NEW.db` |

## Configuration

Settings are read from `.env` (copy `.env.example`; it contains placeholders only) or from `NJORD_*` environment variables.

| Variable | Default | Meaning |
|---|---|---|
| `NJORD_DB_PATH` | `data/njord.db` | SQLite file. Relative paths are resolved from the repository root. |
| `NJORD_SESSION_TTL_HOURS` | `12` | Session lifetime. |
| `NJORD_COOKIE_SECURE` | `false` | Set `true` only behind HTTPS: marks the cookie Secure and sends HSTS. |
| `NJORD_ALLOWED_HOSTS` | `["localhost","127.0.0.1"]` | Host names the server answers to and accepts an `Origin` from. |
| `NJORD_REPORTING_CURRENCY` | `GBP` | Currency of all totals until one is chosen at setup; after that, Settings decides. |
| `NJORD_FX_AUTO_FETCH` | `false` (`true` in `scripts/serve.sh`) | Fetch exchange rates and share prices while the server runs. |
| `NJORD_FX_REFRESH_HOURS` | `6` | How often. |
| `NJORD_MAX_JSON_BYTES`, `NJORD_MAX_UPLOAD_BYTES` | 1 MB, 64 MB | Request size limits (413 above). |

The server binds to `127.0.0.1`. Do not change that unless you have read [`security/HARDENING.md`](security/HARDENING.md).

## Architecture

A modular monolith: one FastAPI process, one SQLite database (WAL mode, foreign keys on), one React and TypeScript bundle served by the same process.

- `apps/core`: Python backend. `accounts`, `ledger` (snapshots, FX), `imports` (CSV and PDF readers, stored CSV formats, undo), `reporting` (every number the dashboard shows), `mortgage`, `savings`, `forecast`, `planner`, `markets`, `security` (sessions, CSRF, headers, audit), SQLAlchemy 2 and Alembic migrations.
- `apps/dashboard`: React, Vite and Tailwind. It only formats what `reporting` computes.
- `scripts/`: run, check, secret-scan and example-data scripts. `security/`: threat model and hardening notes. `docs/`: architecture, decision records and the design system ([Corriente](docs/design/corriente.md)).

See [`docs/architecture/overview.md`](docs/architecture/overview.md) and the [documentation index](docs/README.md).

## Privacy and security model

What it protects:
- Your data stays on your machine. The only outbound requests are the two below, and they carry no amounts, account numbers or descriptions.
- Passwords use Argon2id. Sessions are random tokens (only a hash is stored) in an `HttpOnly`, `SameSite=Strict` cookie. Every write needs a CSRF token and a same-site `Origin`. Login attempts are rate limited. Responses carry a strict Content-Security-Policy (no inline script). Uploads are size limited, and PDFs are treated as untrusted (page, text, decompressed-size and time limits).
- Logs, error responses and the audit log never contain amounts, descriptions, tokens or account numbers.
- Backups are AES-256-GCM encrypted with a scrypt-derived key and are written readable by you only.

Honest limits:
- The database file is **not encrypted at rest**. Use full-disk encryption. Anyone with access to your account on the machine, or to an unencrypted copy of `data/`, can read everything.
- It is built for local use by one household. It has not been through an independent security review, has no multi-factor sign-in, and must not be exposed to the internet as it stands.
- Rate limiting is in memory. PDF parsing happens in-process with limits, not in a sandbox.
- It is a hobby project: dependency vulnerabilities are checked by `scripts/check.sh` but nobody is watching them for you.

The full model and the audit findings are in [`security/THREAT_MODEL.md`](security/THREAT_MODEL.md) and [`security/WEB_SECURITY.md`](security/WEB_SECURITY.md). To report a vulnerability see [`SECURITY.md`](SECURITY.md).

### External services

All are optional. `NJORD_FX_AUTO_FETCH=false`, or Settings › Exchange rates › Only when I ask, stops the automatic fetch; then nothing is sent unless you press "Refresh prices" in Markets or "Fetch the history" after changing the general currency, or run `fetch-fx`. Type rates and prices by hand instead.

1. **Frankfurter** (`api.frankfurter.dev`) republishes European Central Bank reference rates, with no key. Sent: a currency pair and a date range.
2. **Yahoo Finance's unofficial chart endpoint** (`query1.finance.yahoo.com`) for daily share closing prices, with no key. Sent: a ticker and a date range. It is **not an official API**: it can change, break or be withdrawn without notice, and Yahoo's terms may restrict its use. `njord/markets/prices.py` is the only file that knows its shape, so it can be swapped for a keyed provider.
3. **Let's Encrypt and Cloudflare's API**, only in the home-network mode with your own domain (`NJORD_TLS=cloudflare`). Caddy, not Njord, asks for the certificate and renews it about every 60 days. Sent: the name (e.g. `njord.example.com`) and a TXT record proving you own it.

## Development

```bash
scripts/check.sh      # ruff, pytest, pip-audit, TypeScript, vitest, pnpm audit, secret scan
```

Backend: `cd apps/core && .venv/bin/python -m pytest -q`; lint with `.venv/bin/ruff check . && .venv/bin/ruff format .`. Frontend: `cd apps/dashboard && pnpm vitest run && pnpm tsc --noEmit`.

Tests and development use synthetic data only; real statements and databases are git-ignored (`data/`, `data_seed/`, `*.pdf`, `*.csv`, `.env`). `scripts/scan_secrets.py` blocks credentials, statement files, sort codes, account and card numbers, email addresses, home-directory paths and any private terms you list in a local `.njord-private-terms` file. See [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`CLAUDE.md`](CLAUDE.md) (the engineering conventions).

## Backup and restore

```bash
apps/core/.venv/bin/python -m njord.cli backup --out ~/njord-backup.njordbak      # prompts for a passphrase (12+ characters)
apps/core/.venv/bin/python -m njord.cli restore --from ~/njord-backup.njordbak --to restored.db
```

Backups are consistent online copies made with SQLite's backup API, so they are safe while the app runs. Restore refuses to overwrite an existing file and checks the database's integrity. Copying `data/njord.db` with `cp` while the server runs is **not** a safe backup (the write-ahead log is a separate file). Keep backups on another device, keep the passphrase somewhere else, and try a restore before you need one. The export buttons in Settings produce JSON and CSV for portability, but they do not include everything the backup does.

## Roadmap

See [`ROADMAP.md`](ROADMAP.md) for phases and [`BACKLOG.md`](BACKLOG.md) for known limits and next steps. Live bank connections are deliberately out of scope.

## Disclaimer

Njord is a personal record-keeping and planning tool, **not financial, tax, legal or investment advice**. Figures, forecasts, mortgage projections, interest estimates and savings plans are calculations from the data you give it and from assumptions you can see; they can be wrong, and a forecast is not a balance. It is UK-focused (GBP by default, a 6 April to 5 April tax year, UK statement formats) and has not been checked against every product's terms. Check important figures against your bank. You use it at your own risk, with no warranty, as the licence says.

## Licence

GNU Affero General Public License v3.0 only (`AGPL-3.0-only`). See [`LICENSE`](LICENSE), [ADR 0006](docs/decisions/0006-licensing-stance.md) and [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md). If you modify Njord and let other people use it over a network, you must offer them your modified source. Private use by a household creates no obligation.

Copyright (c) 2026 Víctor Moreno.
