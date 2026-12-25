# Threat model

Status: reviewed against the code on 2026-12-01 (first security audit, before the first public commit). Njord is built for local use by one household; nothing here has been deployed or exposed to the internet. Must be reviewed again before any connector, any exposed port beyond localhost, or any deployment.

## Assets
- Household balances, account metadata and (from Phase 2) transactions.
- Credentials and tokens (future): bank consents, OAuth tokens.
- Original statements and imports.
- Backups.
- The audit log.

## Actors and scenarios

| Threat | Example | Primary mitigations |
|---|---|---|
| External attacker | Internet scan finds the app | Binds to 127.0.0.1 only (scripts and defaults); Host-header allow-list (DNS rebinding); Argon2id; login rate limits per address and per address+username; sessions of 12 hours; not to be exposed publicly (Tailscale or WireGuard if remote) |
| Stolen or lost device | Laptop theft | Full-disk encryption; session expiry; encrypted backups; no plaintext secrets in the repo |
| Compromised VPS host | Root on the box | Limits blast radius only. A running app needs its key; encryption at rest does not help here. Minimise stored secrets, keep tokens revocable, monitor, keep backups off-host |
| Stolen backup | Backup bucket leaked | Backups encrypted with a key stored separately from the backup |
| OAuth or bank token theft | Token read from the DB | Encrypt tokens; read-only scopes only; revocation path; short-lived where possible |
| Dependency compromise | Malicious package release | Pin and audit dependencies; lockfiles; vulnerability scanning; minimal dependency set |
| Malicious uploaded document | Crafted PDF or CSV | Request-size middleware (413 above 1 MB JSON / 64 MB upload); per-file caps (a CSV: 2 MB, 20,000 rows, 200 columns; below, "Importing any bank's CSV"); PDF text only (nothing executed or rendered), at most 40 pages and 60,000 characters a page, decompressed streams capped at 4 MB each and 16 MB a file, LZW and run-length streams refused, 30 second deadline, every parser failure becomes a plain 422; statements are checked against their own printed balances. Not yet: a separate low-privilege parsing process |
| Untrusted email (future) | Spoofed "Yonder" mail | Treat as untrusted; sender and header checks; extract only expected fields; store snapshots, not raw email |
| Web attacks | XSS, CSRF, SQL injection | React text rendering (no HTML sinks); CSP with `script-src 'self'`; four CSRF layers (SameSite=Strict cookie, per-session token on every write, Origin check, JSON-only); SQLAlchemy parameters, no string-built SQL. Details and the route-by-route table: `WEB_SECURITY.md` |
| Privilege escalation | One member reads the other's private data | Explicit authorisation checks on every endpoint; tests for each view |
| Log leakage | Amounts or tokens in logs | The background refresh logs counts only (no tickers, currency pairs or tracebacks); database errors hide statement parameters; audit details reject keys such as `amount`, `token`, `password`; tests assert tokens and tickers are absent from logs |
| Data corruption | Bad import, bug, crash | Idempotent imports, preview before commit, audit events, consistent backups, tested restore |
| Wrong numbers | Float rounding, double counting | Integer minor units; central tested reporting module; property-based tests |

## Outbound network
Two services are contacted, over HTTPS only, by one guarded function (`njord/outbound.py`): Frankfurter (ECB reference rates; sends a currency pair and a date range) and Yahoo Finance's unofficial chart endpoint (sends a ticker and a date range). Each URL must sit under a pinned prefix (scheme, host, path); redirects are never followed; certificates are verified with the system store; answers are capped (2 MB and 4 MB) and the whole exchange has a 30 second deadline; failures are reported as one plain message. Tickers are validated before they enter a URL path. Nothing else makes outbound requests, and no amount, account number or description is ever sent. `NJORD_FX_AUTO_FETCH=false` switches off the automatic fetch; after that only an explicit action reaches out ("Refresh prices" in Markets, `POST /api/markets/refresh`, or the `fetch-fx` command), and Njord works from typed rates and prices.

## Findings of the 2026-12-01 audit
All fixed with regression tests (`apps/core/tests/test_hardening.py`, `test_csrf.py`, `test_export_backup.py`, `test_scan_secrets.py`, `apps/dashboard/src/lib/xss.test.tsx`), except where noted.

| Severity | Finding | Status |
|---|---|---|
| Medium | `POST /api/markets/packages/preview` required a session but not the CSRF token | Fixed; a test now fails for any state-changing route without it |
| Medium | Request bodies were unbounded before handlers ran (uploads were spooled to disk in full) | Fixed: 413 above 1 MB JSON / 64 MB multipart, by declared length and while streaming |
| Medium | Outbound fetchers followed redirects, only bounded time per read, and re-used a prefix check | Fixed: shared HTTPS-only fetcher, pinned prefix, no redirects, total deadline, size cap |
| Medium | PDF parsing had no bound on decompressed size (compression bomb) | Fixed: per-stream and per-file caps, LZW and run-length refused, time limit, page cap passed to the parser |
| Medium | The refresh thread held a SQLite write lock while waiting on the network, so web writes could fail with "database is locked" | Fixed: commit between network calls, `busy_timeout` 15 s (the retry logic in `fx/schedule.py` was added in parallel) |
| Low | Sign-in had no cross-site (login CSRF) protection | Fixed: Origin check, JSON-only bodies |
| Low | Login limiter keyed on address+username only and never freed memory | Fixed: second per-address limit, idle sweep, key cap |
| Low | A new sign-in did not retire the presented session; expired sessions were never purged; unlimited sessions per user | Fixed: old session revoked, expired rows purged, newest 10 kept |
| Low | Database errors echoed bound parameter values (amounts, descriptions) into logs | Fixed: `hide_parameters=True` |
| Low | Refresh logs named tickers and currency pairs; failure logged a traceback | Fixed: counts and exception type only |
| Low | Headers lacked `object-src`, explicit `script-src`, Permissions-Policy, COOP/CORP, HSTS; a refused Host got no headers | Fixed |
| Low | Backup key derivation used scrypt N=2^15, below OWASP's minimum | Fixed: N=2^17 stored in an authenticated header, old backups still restore; atomic 0600 write |
| Low | Ticker validated with `$` (accepts a trailing newline) and not re-checked when building the URL | Fixed |
| Info | Uploaded file names are used for display only (truncated to 120 characters), never as paths; no raw SQL beyond PRAGMAs and `BEGIN`; no CORS; OpenAPI and docs disabled | Verified, tests added |
| Info | `ValueError` text from validation is returned in 422 answers (domain messages such as "end must not be before start") | Accepted; unhandled errors give a generic 500 |
| Open | In-memory rate limiter resets on restart; fixed session lifetime; no password-change screen; CSP allows inline styles; PDF parser runs in-process | Documented in `BACKLOG.md` |

## Key management
- Passwords: Argon2id.
- Application secrets and tokens: encrypt with a maintained AEAD library. Never custom cryptography.
- Protects against stolen storage and backups. Does not protect against a compromised running host, because the host must hold or reach the key.
- Backups: AES-256-GCM with a key from scrypt (N=2^17, r=8, p=1), a random salt and nonce per file, the header authenticated, written 0600 via a temporary file and rename. Restore never overwrites an existing file and runs an integrity check. The passphrase is prompted for, never taken from the command line or environment.
- The database itself is not encrypted at rest: use full-disk encryption. A running app needs its data, so encryption at rest would only protect a stolen disk, which disk encryption already does.
- No tokens or keys are stored by the application today. If a connector is ever added, tokens must be encrypted with an AEAD library and the key kept outside the database (an open decision).

## External integrations (future)
- Open banking: read-only account information only. Never payment initiation.
- Gmail: `gmail.readonly` exposes the whole mailbox and cannot be limited by Google to one sender. Prefer manual upload or forwarding only Yonder mail to a dedicated mailbox.
- No scraping. No undocumented private APIs.

## Out of scope for the MVP
Live integrations, email ingestion, multi-tenant use, public exposure.

## Review triggers
Update this document before: adding any connector, adding file parsing beyond CSV, exposing any port beyond localhost, or deploying.

## Importing any bank's CSV, and undo

- **A stored format is data from the owner, applied to untrusted files.** Njord reads a CSV it has no built-in reader for through a mapping (which column is the date, the description, the amount, the balance) that a person confirmed once and Njord stores as JSON in `import_format`. The mapping is validated by a strict schema (every column it names must be in the file's header, with limits on lengths and counts) and applied by fixed code. Nothing from a file or from a mapping is evaluated, executed or used to build SQL, a path or a URL; values reach the dashboard as text. Amounts go through the integer parser, never a float.
- **Reading is bounded.** One CSV is at most 2 MB, 20,000 data rows and 200 columns, and the encoding, delimiter and header are worked out by fixed rules; a binary or unreadable file is refused with a plain 422.
- **No statement data is stored as a format.** A first row that is really data (it has a date or an amount in it) is refused as a header, so a file without column names cannot have its first payment saved as "the column names". A format keeps the header's names and the mapping, never a row. The preview's row errors say what is wrong with a line ("the date is not readable") and never repeat what was in the cell.
- **Uncertain matches are never merged silently.** A guessed mapping is shown and confirmed by a person before anything imports through it, and a file whose columns several banks share asks which bank it is. In a household of more than one person, a file that names no bank account (a reference with fewer than six digits, or longer than 40 characters; mortgage summaries aside) goes to an account only by a person's answer, or when it carries on from one account: its opening balance is not zero and is the balance that account had reached just before (from a record at most 45 days older), the account has had this kind of file, it holds no payment in the file's days that the file lacks, and no other possible account matches. A shared reference or an earlier import never chooses. The preview says why, with "Not this account?", and a commit imports only into the account a person chose or the preview showed. The limit: two accounts can reach the same balance to the penny. Njord asks when it can see both; if the right account has nothing stored to compare, the file is shown as the other person's, and the person has to read the card (undo corrects it).
- **Audit and logs carry ids and counts.** `import.format.add` and `import.format.delete` record the format's id; `import.undo` records the import's id, how many payments and balances it removed and the ids of the accounts it touched; `account.create` records the account's id and type. No amount, description, bank reference or file name is written to the audit log or to any log. Header names and bank names are shown in the app, not logged.
- **Undo is one transaction and keeps its trace.** `DELETE /api/imports/{batch_id}` removes the import's payments and balances together or not at all. The import itself stays, marked undone with the time, and its file hash is changed so the same file can be imported again; its provenance (file kind, period, counts, which format) remains in the account's list. The bank reference an import gave the account (its first file naming one) goes back too once no standing import of the account names it (imports that name none, such as a CSV with no account column or a balances file, do not keep it), so a file put in the wrong account asks again instead of going there by itself; a reference the account was created with stays. Deleting a format never removes payments already imported with it.
- **Same session rules as the rest.** Every route needs the session and, for writes, the CSRF token and a same-site `Origin` (`WEB_SECURITY.md`).

## First run and the household

While nobody can sign in, the server makes a one-time setup code at start and prints it in its own output (the terminal, or `docker compose logs njord`). `POST /api/setup` needs it to create the household and the first sign-in, so someone who can reach the port but not see the server's output cannot claim a new install. The code lives in memory, a restart makes a new one, wrong codes are rate-limited, and setup closes once a sign-in exists. After that, everyone signed in is equal: they can add people, give a person a sign-in, set a new password for someone who lost theirs and remove someone else's sign-in (both end that person's sessions). There is no administrator and no recovery by email; if nobody can sign in any more, a new sign-in is made with `create-user` on the server.

## On the home network

With `compose.home.yaml`, devices on the household's Wi-Fi reach Njord over HTTPS through Caddy, with either a Let's Encrypt certificate for a name the household owns or a certificate from a local authority each device trusts once. With a real certificate, the name is public in certificate-transparency logs and its DNS record holds a private address; the Cloudflare token in `.env` can change that zone's DNS, so `.env` must stay private (it is never in Git or the image). Traffic on the Wi-Fi is encrypted; the cookie is `Secure`; Njord accepts only the configured host and takes each device's address from Caddy for the sign-in limits. Anyone on the network can reach the sign-in page, so passwords (12 characters or more), the rate limits and the setup code matter more than on a single computer. The ports must not be forwarded to the internet.

## The desktop app

- **The window and the host-only routes.** The app runs Njord on `127.0.0.1` and gives its own window a random token at each launch, through a script that hands it only to Njord's own address. The routes under `/api/host/` (the setup code, a new password for someone who lost theirs, sharing, adding a device) need that token from loopback and answer 404 to anything else, so a device on the network or another site in a browser cannot use them. Another program running as the same user could read the token from the backend's environment; a same-user attacker can already read the database file and is out of scope. Put plainly: anyone who can use this computer's account while Njord runs can set a new password for any member in a few clicks, so the computer's own sign-in protects the household's. And a script injected into the app's window would reach the host routes too; the strict Content Security Policy (no inline script, nothing from other origins) is what stands in the way.
- **Sharing on the home network** is off by default. When on, Njord listens with HTTPS on the home address only, and only while the computer is on the network where sharing was turned on: the router's hardware address as well as the address range (cafés and offices reuse the same ranges). Anywhere else, or when the network cannot be read, nothing listens. The allowed host and the Origin check follow the live address.
- **The household's certificate authority** is made on this computer, its key readable only by the user in the app's data folder. It is name-constrained (critical) to the private address ranges and `.local` names, so a stolen key cannot be used to impersonate any public site to the household's devices, on platforms that honour the constraints (checked device by device; a platform that does not is not offered browser pairing and waits for the mobile app: on 2026-12-04 Android's Chrome honoured neither the address nor the name constraint, so Android is left out).
- **Adding a device** uses a plain-HTTP page on the home network for at most ten minutes, behind a short code that is rate-limited. It is trust on first use: someone already on the Wi-Fi at that moment could try to swap the certificate. Both screens show the same short fingerprint (eight characters) for anyone who wants to compare: it catches a mistake, not a prepared attacker. Installing the certificate does not grant access: every device still signs in.
- **Docker's local-certificate mode** installs Caddy's root on each device, which is not name-constrained; the own-domain mode is the recommended one.
