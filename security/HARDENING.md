# Production hardening requirements

Requirements for any deployment beyond one household member's own machine. Njord is built and audited for local use (`THREAT_MODEL.md`); nothing below is implemented or deployed yet unless stated.

## Already in the application
- Binds to `127.0.0.1`; refuses other `Host` headers (`NJORD_ALLOWED_HOSTS`).
- Argon2id passwords, 12-hour sessions, `HttpOnly` `SameSite=Strict` cookie scoped to `/api`, CSRF token, Origin check, login rate limits, request-size limits, strict CSP and security headers, audit log.
- When serving over HTTPS set `NJORD_COOKIE_SECURE=true` (this also sends HSTS) and list the real hostname in `NJORD_ALLOWED_HOSTS`. Run behind a reverse proxy that terminates TLS and forwards the client address, otherwise the rate limiter sees only the proxy.

## Host
- Dedicated VPS, independent from other public-facing infrastructure.
- SSH key authentication only. Password login and root login disabled.
- Automated security updates.
- Firewall with minimal exposed ports. The application is not publicly reachable.
- Private access through Tailscale or WireGuard.
- Monitoring and security alerts.

## Containers (Docker Compose)
`Dockerfile` and `compose.yaml` (December 2026) are for running Njord on your own machine and already do the first four:
- Non-root containers. (Done: user `njord`, uid 10001.)
- Drop Linux capabilities. No privileged containers. (Done: `cap_drop: [ALL]`, `no-new-privileges`.)
- No Docker socket exposure. (Done: none mounted.)
- Read-only filesystems where practical. (Done: read-only root, `/tmp` in memory, data in a named volume.)
- Restricted container networking. (Local compose publishes on `127.0.0.1` only; a server needs more.)
- Image and dependency vulnerability scanning.
- Behind Docker's port mapping every request seems to come from the bridge address, so the sign-in rate limiter cannot tell clients apart; a reverse proxy that forwards the client address is required beyond localhost.

### Home network mode (`compose.home.yaml`)
For one household's own Wi-Fi, not the internet: Caddy terminates HTTPS and forwards to Njord, which publishes no port of its own. The certificate is either a real Let's Encrypt one for a name the household owns (`NJORD_TLS=cloudflare`: a DNS-01 challenge through Cloudflare's API, so nothing is opened to the internet; the API token lives only in `.env`, scoped to "Edit zone DNS" on that one zone) or one from Caddy's local authority (`NJORD_TLS=internal`, the default, which each device trusts once). `localhost` always gets a local certificate, for the computer that runs it. Caddy is built with the `caddy-dns/cloudflare` module (Apache-2.0) and its binary carries no file capabilities. Njord runs with `NJORD_COOKIE_SECURE=true` (Secure cookie, HSTS except for `localhost`, which browsers would otherwise pin to HTTPS for a year), `NJORD_ALLOWED_HOSTS` set to `NJORD_HOST`, and takes the client address from Caddy (`FORWARDED_ALLOW_IPS`), so sign-in limits see each device. Caddy runs as an unprivileged user (`docker/caddy.Dockerfile`) with no capabilities, `no-new-privileges` and a read-only filesystem; ports 80 and 443 are allowed by the container's own `net.ipv4.ip_unprivileged_port_start`. Its admin API is off. On a laptop, `NJORD_HOME_BIND` publishes the ports on the home address only, so on another network nothing listens (behind Docker Desktop every client arrives from its gateway address, so filtering by client address is not possible). Do not forward its ports on the router; for access from outside the home, use the Host section above (VPN, no public exposure).

### Desktop app (`apps/desktop`)
- The backend listens on `127.0.0.1` only, on a free port, and exits as soon as its stdin closes: quitting the app, or a crash, leaves nothing listening (checked by hand with `kill -9`).
- Port 8443 (HTTPS) is open only while sharing is on and the computer is on its home network; port 8444 (plain HTTP) only while "Add a device" is open, ten minutes at most.
- The window loads only Njord's own address (navigation elsewhere is refused) and has no Tauri IPC permission at all; the page calls the backend over HTTP.
- The bundled Python never writes into the signed, read-only app bundle (`PYTHONDONTWRITEBYTECODE`); the setup code is never printed to the backend's output.
- Automatic fetching of rates and prices is off until someone turns it on in Settings.
- No developer certificate until signing is decided (macOS: System Settings › Privacy & Security › Open Anyway; Windows: SmartScreen › Run anyway). The macOS app is signed ad hoc, which names no developer but keeps the bundle's seal complete; `scripts/desktop/build.sh` fails if it is not.

## Application
- HTTPS (certificate approach decided in Phase 6).
- MFA and device approval for sign-in.
- Separate production configuration and secrets. No secrets in the image or in Git.
- Secure headers, rate limiting, audit logging.

## Backups
- Encrypted, off-site, key stored separately.
- Restoration documented and tested before go-live, then periodically.

## Open questions
- Enable Banking requires an HTTPS redirect URL (`http://localhost` is rejected). Plan: a private hostname (for example `njord.example.com`) as an unproxied DNS record pointing at the VPS's Tailscale address, with a certificate from a DNS-01 challenge, so the callback is reachable only from devices on the tailnet. Scope any DNS API token as narrowly as possible (or delegate `_acme-challenge` to a separate zone), because a token that can edit the zone can edit every other record in it.
- The callback lands on a cross-site navigation, so `SameSite=Strict` cookies are not sent: the callback must be a front-end route that then calls the API same-site with the session cookie and CSRF token, and must check a `state` bound to the user's session. Remove `code` and `state` from the address bar after reading them.
- Whether OAuth callbacks (if Gmail or Enable Banking are used) can be satisfied without public exposure. Enable Banking's acceptance of private redirect hosts and Google's acceptance of `*.ts.net` are both unverified. Any exception must be documented with its security implications.
