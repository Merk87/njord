# Security policy

Njord handles personal financial data, so security reports are welcome and taken seriously. It is a hobby project built for one household, maintained by one person, with no support commitment.

## Reporting a vulnerability

Please do **not** open a public issue for a security problem.

Report it privately through GitHub: on the repository page choose **Security**, then **Report a vulnerability** (private vulnerability reporting). If that is not available, open a public issue that says only "I have a security report, please contact me" and give no details; the maintainer will arrange a private channel.

Include what you found, how to reproduce it with **synthetic data only**, and the version or commit. Never send real statements, balances, account numbers, keys or tokens, even if you found them in your own copy.

You can expect an acknowledgement within about a week and a fix or an explanation as time allows. Please allow reasonable time before disclosing publicly. There is no bounty.

## Scope

In scope: the code in this repository (authentication and sessions, CSRF, uploads and PDF/CSV parsing, outbound requests, backup and restore, the dashboard).

Out of scope or known: the limits listed under "Honest limits" in the README and in [`security/THREAT_MODEL.md`](security/THREAT_MODEL.md) (no encryption at rest, local-use design, no multi-factor sign-in, in-process PDF parsing); vulnerabilities in third-party services; findings that need an attacker who already controls your machine or your account on it; running Njord exposed to the internet, which is not supported.

## Supported versions

Only the latest commit on `main`.

## If you ever committed real data by mistake

Removing a file in a later commit does not remove it from history. Treat anything that was pushed as public: rotate any credential, and ask GitHub support to purge cached views after rewriting history. Run `scripts/check.sh` (which includes `scripts/scan_secrets.py`) before every commit.
