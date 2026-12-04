# ADR 0010: The desktop app and the household's own certificate authority

Status: accepted (2026-12-04)

## Context
Njord ran from a terminal (Python and Node, or Docker). Opening it from the household's phones needed the Docker home mode, which works with a domain the household owns and a DNS provider's token, or with a local certificate every device has to trust; each path stopped a non-technical household somewhere (warnings, Docker Desktop's privileged ports, the computer's address changing, a laptop on other networks). Njord must not become a hosted service: no server of ours may hold or relay anyone's data.

## Decision
Considered, from the design of 2026-12-04:
1. Own domain and a public certificate: no warnings, but needs a domain, a token and Docker.
2. A free name service and Let's Encrypt: no domain to buy, but outside services, a token, and routers that block private addresses in DNS.
3. An overlay-network app (Tailscale): real certificates, but an app and an account on every device.
4. **Chosen:** a desktop app (Tauri 2, bundling a standalone Python 3.15) that runs Njord on the household's computer, with its own certificate authority, name-constrained to home addresses and trusted once per device through a QR-guided page; later, a mobile app that pins the certificate and needs no trust step.
5. Plain HTTP at home: rejected, passwords and figures would be readable on the Wi-Fi.

## Consequences
- New dependencies: Tauri 2 and two of its plugins (single instance, autostart), python-build-standalone, `segno` for the QR code, `getrandom` in the app.
- The backend gains host-only routes, a sharing listener that pauses away from home, and a pairing page; the dashboard gains Settings › Phones and other devices.
- The Alembic migrations moved inside the `njord` package so an installed Njord can create its database.
- Installers are built locally or on GitHub as artifacts until publishing and signing are decided (no remote deployment before Phase 6).
- The Docker path stays for Linux and technical users.
