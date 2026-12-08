# Web security: CSRF and XSS

What protects the dashboard and API against cross-site request forgery and script injection, and the tests that keep it that way. Last audited 2026-12-01.

## CSRF

Four independent layers. A forged request has to beat all of them.

1. **Session cookie**: `njord_session`, `HttpOnly`, `SameSite=Strict`, path `/api`, `Secure` when `NJORD_COOKIE_SECURE=true`. A browser does not send it on a cross-site request at all. Only a SHA-256 hash of the token is stored.
2. **CSRF token on every write**: the `csrf_protected` dependency (`apps/core/njord/api/deps.py`) requires an `X-CSRF-Token` header equal to the token of the session, compared with `secrets.compare_digest`. The token is random (32 bytes), per session, returned only in the JSON body of sign-in and `/api/auth/me`, never in a cookie, URL, log line or audit detail. A cross-site page cannot read it (no CORS headers are ever sent) and cannot set a custom header without a preflight that the API does not answer.
3. **Origin check on every write**: a request whose `Origin` header names a host outside `NJORD_ALLOWED_HOSTS` (or is `null`) is refused with 403 before routing (`njord/security/origin.py`). This also covers sign-in, which has no session to protect (login CSRF).
4. **JSON only**: sign-in and the JSON routes accept `application/json` bodies; an auto-submitted HTML form (`application/x-www-form-urlencoded` or `text/plain`) is rejected with 422.

GET routes never change state. The one deliberate exception is the audit note written by `GET /api/export/json` and `/export/csv` (an append to the audit log, no data change); it needs the session cookie, which `SameSite=Strict` withholds cross-site.

### Every state-changing route

Generated from the routers by `apps/core/tests/test_csrf.py`, which reads the same list. Three state-changing routes have no CSRF token because no session exists yet: `POST /api/auth/login` (protected by the Origin check, JSON-only bodies and the rate limiter), and `POST /api/setup` and `POST /api/setup/check`, the first run. Setup also needs the one-time setup code the server prints in its own output while nobody can sign in (eight characters from 31, about 40 bits, compared in constant time; the check and the setup share a limit of 5 attempts per 5 minutes per address), and it closes for good once the first sign-in exists. `GET /api/setup` answers only whether setup is needed.

The desktop app's own window is the other exception. Routes under `/api/host/` need no session and no CSRF token: they require the app's token in an `X-Njord-Host` header and a request from loopback (`host_only`), and answer 404 otherwise. A cross-site page cannot set that header without a CORS preflight, which Njord never allows, and the Origin check still applies. `apps/core/tests/test_host.py` checks that every route under that prefix depends on `host_only`. The pairing page for adding a device is a separate listener with GET routes only, plain HTML with no script and `Content-Security-Policy: default-src 'self'`.

| Method | Path | `csrf_protected` | Body |
|---|---|---|---|
| POST | `/api/accounts` | yes | JSON or none |
| DELETE | `/api/accounts/{account_id}` | yes | JSON or none |
| POST | `/api/accounts/{account_id}/close` | yes | JSON or none |
| PUT | `/api/accounts/{account_id}/currency` | yes | JSON or none |
| PUT | `/api/accounts/{account_id}/owners` | yes | JSON or none |
| POST | `/api/auth/logout` | yes | JSON or none |
| PUT | `/api/auth/password` | yes | JSON or none |
| PUT | `/api/categories/rules` | yes | JSON or none |
| PUT | `/api/categories/rules/bulk` | yes | JSON or none |
| POST | `/api/checkin` | yes | JSON or none |
| POST | `/api/close` | yes | JSON or none |
| POST | `/api/flows` | yes | JSON or none |
| DELETE | `/api/flows/{flow_id}` | yes | JSON or none |
| DELETE | `/api/flows/{flow_id}/entries/{period}` | yes | JSON or none |
| PUT | `/api/flows/{flow_id}/entries/{period}` | yes | JSON or none |
| PUT | `/api/forecast/assumptions/{account_id}` | yes | JSON or none |
| POST | `/api/fx-rates` | yes | JSON or none |
| DELETE | `/api/fx-rates/{rate_id}` | yes | JSON or none |
| POST | `/api/fx-rates/fetch` | yes | JSON or none |
| POST | `/api/goals` | yes | JSON or none |
| DELETE | `/api/goals/{goal_id}` | yes | JSON or none |
| POST | `/api/imports/formats` | yes | multipart upload (one CSV) and form fields |
| POST | `/api/imports/formats/preview` | yes | multipart upload (one CSV) and form fields |
| DELETE | `/api/imports/formats/{format_id}` | yes | JSON or none |
| POST | `/api/imports/snapshots/commit` | yes | multipart upload |
| POST | `/api/imports/snapshots/preview` | yes | multipart upload |
| POST | `/api/imports/transactions/commit` | yes | multipart upload |
| POST | `/api/imports/transactions/preview` | yes | multipart upload |
| DELETE | `/api/imports/{batch_id}` | yes | JSON or none |
| POST | `/api/inbox/accounts` | yes | JSON |
| POST | `/api/inbox/commit` | yes | multipart upload |
| POST | `/api/inbox/preview` | yes | multipart upload |
| POST | `/api/institutions` | yes | JSON or none |
| POST | `/api/markets/packages` | yes | JSON or none |
| POST | `/api/markets/packages/preview` | yes | JSON or none |
| POST | `/api/markets/positions` | yes | JSON or none |
| DELETE | `/api/markets/positions/{position_id}` | yes | JSON or none |
| POST | `/api/markets/refresh` | yes | JSON or none |
| POST | `/api/members` | yes | JSON or none |
| PUT | `/api/members/{member_id}` | yes | JSON or none |
| DELETE | `/api/members/{member_id}` | yes | JSON or none |
| PUT | `/api/mortgages/{account_id}` | yes | JSON or none |
| POST | `/api/mortgages/{account_id}/import/commit` | yes | multipart upload |
| POST | `/api/mortgages/{account_id}/import/preview` | yes | multipart upload |
| POST | `/api/mortgages/{account_id}/overpayments` | yes | JSON or none |
| DELETE | `/api/mortgages/{account_id}/overpayments/{overpayment_id}` | yes | JSON or none |
| POST | `/api/mortgages/{account_id}/terms` | yes | JSON or none |
| DELETE | `/api/mortgages/{account_id}/terms/{term_id}` | yes | JSON or none |
| PUT | `/api/planner/buffers/{account_id}` | yes | JSON or none |
| PUT | `/api/planner/items` | yes | JSON or none |
| POST | `/api/savings/{account_id}/terms` | yes | JSON or none |
| PUT | `/api/settings/currency` | yes | JSON or none |
| PUT | `/api/settings/fetching` | yes | JSON or none |
| DELETE | `/api/savings/{account_id}/terms/{term_id}` | yes | JSON or none |
| POST | `/api/snapshots` | yes | JSON or none |
| DELETE | `/api/snapshots/{snapshot_id}` | yes | JSON or none |
| PUT | `/api/transactions/{transaction_id}` | yes | JSON or none |
| POST | `/api/users` | yes | JSON or none |
| DELETE | `/api/users/{user_id}` | yes | JSON or none |
| PUT | `/api/users/{user_id}/password` | yes | JSON or none |

Importing any bank's CSV, the start page and undo add these:

- `POST /api/imports/formats/preview` and `POST /api/imports/formats` take one CSV and two form fields, `mapping` (JSON text) and `bank`. The preview changes nothing; it is a POST because it carries a file. Both refuse a file over 2 MB (`MAX_BYTES`), with more than 20,000 data rows (`MAX_ROWS`) or more than 200 columns, with 422. A bank's name already saved for the same columns gives 409.
- `POST /api/inbox/preview` and `/commit` gain a form field `formats` (JSON text: file name to saved format id), chosen when several banks' formats share a header. The upload limits are those of the Inbox: 2 MB per file, 60 MB together, at most 100 files, and the request-size middleware's 64 MB above all. A `formats` or `assignments` value that is not the expected JSON gives 422.
- `POST /api/inbox/accounts` creates the account a file proposed. It takes JSON (name, type, currency, bank, bank reference and owners), no upload. A name already used at that bank, or a bank reference another account already holds, gives 409.
- `DELETE /api/imports/{batch_id}` undoes one import: 404 for an unknown import, 409 when it was already undone.
- Two reads need the session and change nothing: `GET /api/imports/formats` (the saved formats and where each was used) and `GET /api/accounts/{account_id}/imports` (an account's imports, newest first). They are covered by the "every API route has `auth`" test below.

### Tests (`apps/core/tests/test_csrf.py`)

- `test_every_state_changing_route_depends_on_csrf_protected` walks every router. A route added later that changes state without `csrf_protected` fails this test with its name, with nothing to update.
- For each of the routes above (parametrised, so each is its own test): no token gives 403, a wrong token gives 403, no session gives 401, the right token passes the CSRF check.
- A token from another user's session is refused; login from a foreign `Origin` is refused and sets no cookie; form and `text/plain` logins are refused; foreign `Origin` values (`null`, look-alike hosts) are refused on writes.
- No GET route changes any table (all GET routes are called against demo data and row counts compared).
- The token never appears in logs, audit details, cookies or any response other than sign-in and `/auth/me`.
- `test_hardening.py` also asserts that every API route (not only writes) has the `auth` or `csrf_protected` dependency, except the health check and sign-in.

## XSS

**Findings (dashboard, `apps/dashboard/src`)**: no `dangerouslySetInnerHTML`, `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, `eval`, `new Function` or `srcDoc` anywhere. Links are in-app addresses built from numeric ids and from values passed through `URLSearchParams` or `encodeURIComponent` (an account page, a Money flow level, a filtered Transactions list), plus the two export downloads (`/api/export/json`, `/api/export/csv`); no `href` or `src` takes a URL from data. No tokens are stored in the browser: the CSRF token lives in a JavaScript variable. `sessionStorage` holds table views and notices dismissed for the session. `localStorage` holds the theme, the person view, cash plan moves dismissed for good, and an unfinished month close (the step and any balances typed but not yet saved, so "Save and finish later" works); signing out forgets the month close. Statement files chosen for a month close stay in memory only. Text from outside Njord (bank descriptions, payee and category names, account and institution names, file names, error messages, tickers) is rendered as React text nodes, which React escapes. Chart tooltips (Recharts `formatter` and the custom Sankey `content`) return strings or text elements, not markup. API error text is shown as text.

**Response headers** (every response, including static files and refused hosts):

| Header | Value |
|---|---|
| `Content-Security-Policy` | `default-src 'self'; script-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'` |
| `X-Content-Type-Options` | `nosniff` |
| `X-Frame-Options` | `DENY` |
| `Referrer-Policy` | `no-referrer` |
| `Permissions-Policy` | camera, microphone, geolocation, payment, usb, interest-cohort all off |
| `Cross-Origin-Opener-Policy`, `Cross-Origin-Resource-Policy` | `same-origin` |
| `Strict-Transport-Security` | one year, only when `NJORD_COOKIE_SECURE=true` (HTTPS) |
| `Cache-Control` | `no-store` on `/api` |

Scripts are `'self'` only: no inline script and no `eval`. The built `index.html` contains one external module script and no inline script. The one weakening is `style-src 'unsafe-inline'`, needed because the charting library sets inline styles on SVG elements; inline styles cannot run script, and `img-src`/`default-src` stop style-based exfiltration to other hosts.

**Tests**: `apps/dashboard/src/lib/xss.test.tsx` pushes `<script>`, `<img onerror>`, `<a href="javascript:...">`, a bare `javascript:` URL and an attribute-breaking string through Accounts (account, institution and member names), Money flow (flow labels, payees, payment descriptions), Transactions and Spending (descriptions, categories, payees, rules, suggestions) and the Inbox (file names, account names, API error messages) and asserts that none became an element, an event attribute or a link. `apps/core/tests/test_hardening.py` asserts the CSP on the dashboard pages, API answers and static files, that the built `index.html` has no inline script, and that `..` paths cannot escape the static directory.

## Residual risks

- Same-site attackers: a vulnerable page on another port of the same host shares cookies' site (`SameSite` is site-based, not origin-based). Serve Njord on its own hostname.
- The CSP allows inline styles (see above).
- Origin checking ignores requests with no `Origin` header (curl, older clients); those are still stopped by the cookie and the token.
