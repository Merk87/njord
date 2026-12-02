#!/usr/bin/env python3
"""Research tool: list the banks Enable Banking exposes for a country (read-only).

Signs a short-lived RS256 JWT with your application's private key and calls
GET https://api.enablebanking.com/aspsps?country=<CC>. It never creates sessions, links
accounts or requests payment permissions. Only public bank metadata is saved.

    apps/core/.venv/bin/python scripts/enablebanking_list_banks.py --key keys/<app-id>.pem

The application id is the key file's name without the extension (Enable Banking saves browser
generated keys as <app-id>.pem). The key and the token are never printed or written anywhere.
"""

from __future__ import annotations

import argparse
import json
import re
import stat
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path

import jwt

API = "https://api.enablebanking.com"
ISSUER = "enablebanking.com"
AUDIENCE = "api.enablebanking.com"
MAX_TTL = 86400
OUT_DIR = Path(__file__).resolve().parents[1] / "docs" / "integrations"  # aspsps-<country>.json


def build_jwt(app_id: str, private_key_pem: bytes, now: int, ttl: int = 3600) -> str:
    if not 0 < ttl <= MAX_TTL:
        raise ValueError(f"ttl must be between 1 and {MAX_TTL} seconds")
    claims = {"iss": ISSUER, "aud": AUDIENCE, "iat": now, "exp": now + ttl}
    return jwt.encode(claims, private_key_pem, algorithm="RS256", headers={"kid": app_id})


def http_get(url: str, token: str) -> tuple[int, bytes]:
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310 - fixed https host
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def _error_text(body: bytes) -> str:
    try:
        data = json.loads(body)
        text = str(data.get("message") or data.get("error") or data)
    except ValueError, AttributeError:
        text = body.decode("utf-8", "replace")
    return text[:200]


def main(
    argv: Sequence[str] | None = None,
    fetch: Callable[[str, str], tuple[int, bytes]] = http_get,
    now: Callable[[], float] = time.time,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--key", required=True, help="path to <app-id>.pem")
    parser.add_argument("--country", default="GB", help="two-letter country code")
    parser.add_argument("--out", type=Path, help="default: docs/integrations/aspsps-<country>.json")
    args = parser.parse_args(argv)

    key_path = Path(args.key)
    try:
        pem = key_path.read_bytes()
    except OSError:
        print(f"error: cannot read key file {key_path}", file=sys.stderr)
        return 1
    if key_path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        print(
            f"warning: the key file is readable by other users; run: chmod 600 {key_path}",
            file=sys.stderr,
        )

    country = args.country.upper()
    if not re.fullmatch(r"[A-Z]{2}", country):
        print("error: --country must be a two-letter code such as GB", file=sys.stderr)
        return 2
    out = args.out or OUT_DIR / f"aspsps-{country}.json"

    try:
        token = build_jwt(key_path.stem, pem, int(now()))
    except ValueError, jwt.PyJWTError:
        print(
            "error: could not sign a token with that key (is it an RSA private key?)",
            file=sys.stderr,
        )
        return 1

    status, body = fetch(f"{API}/aspsps?country={country}", token)
    if status != 200:
        print(f"error: Enable Banking answered HTTP {status}: {_error_text(body)}", file=sys.stderr)
        return 1

    data = json.loads(body)
    banks = data.get("aspsps", [])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    print(f"{len(banks)} banks for {country} (saved to {out}):")
    for name in sorted(str(bank.get("name", "?")) for bank in banks):
        print(f"  {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
