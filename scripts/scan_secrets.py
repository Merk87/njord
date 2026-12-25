#!/usr/bin/env python3
"""Fail if files that Git would commit contain credentials or financial-data files.

Scans tracked files and untracked files that are not git-ignored. Findings never print the
matched secret, only the file, line and reason.

    python3 scripts/scan_secrets.py            # whole repo
    python3 scripts/scan_secrets.py --files a b  # specific files (used by tests and build_demo.sh)
    python3 scripts/scan_secrets.py --root DIR   # another checkout (private terms from DIR)
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

MAX_BYTES = 1_000_000
ROOT = Path(__file__).resolve().parents[1]

PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("private key block", re.compile("-----BEGIN (?:[A-Z0-9]+ )*" + "PRIVATE KEY-----")),
    ("AWS access key id", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("API secret key (sk-...)", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("Slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    (
        "JSON web token",
        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}"),
    ),
    (
        "hard-coded credential assignment",
        re.compile(
            r"""(?i)\b(?:password|passwd|secret|api[_-]?key|access[_-]?token)\b\s*[:=]\s*["'][^"'\s]{12,}["']"""
        ),
    ),
    ("IBAN", re.compile(r"\b[A-Z]{2}\d{2} ?[A-Z]{4}(?: ?\d{4}){3} ?\d{1,4}\b")),
    (
        "home directory path",
        re.compile(r"/(?:Users|home)/(?!you\b|user\b|name\b)[A-Za-z0-9._-]{2,}/"),
    ),
]
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})")
# `icon@2x.png`: the scale suffix of an image file, not an address.
IMAGE_SCALE = re.compile(r"\d+x\.(?:png|jpe?g|webp|gif|svg|ico|icns)", re.IGNORECASE)
SAFE_EMAIL_DOMAINS = {
    "example.com",
    "example.org",
    "example.net",
    "users.noreply.github.com",
    "noreply.github.com",
    "anthropic.com",  # the Co-Authored-By trailer
}
SORT_CODE = re.compile(r"(?<![\d-])(\d{2})-(\d{2})-(\d{2})(?![\d-])")
SAFE_SORT_CODES = {"11-22-33", "99-88-77", "12-34-56", "20-00-00"}  # synthetic ones used in tests
ACCOUNT_NUMBER = re.compile(r"(?i)\b(?:account\s*(?:no\.?|number)\s*:?\s*)(\d{8})\b")
CARD = re.compile(r"(?<!\d)(\d{4})([ -])(\d{4})\2(\d{4})\2(\d{4})(?!\d)")
PRIVATE_TERMS_FILE = ".njord-private-terms"  # git-ignored: your own names, addresses, employers
FORBIDDEN_SUFFIXES = {".db", ".sqlite", ".sqlite3", ".pem", ".key", ".p12", ".pfx"}
STATEMENT_SUFFIXES = {".pdf", ".csv", ".xls", ".xlsx", ".ods", ".ofx", ".qif", ".qfx"}
PRIVATE_DIRS = {"data", "data_seed", "samples", "keys", "backups", "statements"}
SYNTHETIC_FIXTURES = ("tests", "fixtures", "synthetic")


@dataclass(frozen=True)
class Finding:
    path: Path
    line: int
    reason: str


def forbidden_name(path: Path, root: Path) -> str | None:
    try:
        rel = path.relative_to(root)
    except ValueError:
        rel = path
    name = rel.name
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return "environment file must not be committed"
    if rel.suffix.lower() in FORBIDDEN_SUFFIXES:
        return f"{rel.suffix} files hold secrets or financial data"
    if PRIVATE_DIRS & set(rel.parts[:-1]):
        return "files under data/, data_seed/, samples/, keys/ or backups/ must not be committed"
    name_lower = name.lower()
    if ".db-" in name_lower or name_lower.endswith(".db.bak") or ".bak-" in name_lower:
        return "database copies and backups hold financial data"
    if rel.suffix.lower() in STATEMENT_SUFFIXES and not _is_synthetic_fixture(rel):
        return (
            "statement and export files must not be committed "
            "(synthetic fixtures live in tests/fixtures/synthetic/)"
        )
    return None


def _is_synthetic_fixture(rel: Path) -> bool:
    parts = rel.parts
    return any(parts[i : i + 3] == SYNTHETIC_FIXTURES for i in range(len(parts)))


def _is_test_file(path: Path) -> bool:
    return "tests" in path.parts or ".test." in path.name


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def private_terms(root: Path) -> list[str]:
    path = root / PRIVATE_TERMS_FILE
    if not path.is_file():
        return []
    lines = (ln.strip() for ln in path.read_text(encoding="utf-8").splitlines())
    return [ln.lower() for ln in lines if ln and not ln.startswith("#")]


def line_findings(line: str, terms: Sequence[str] = ()) -> list[str]:
    """Reasons this one line looks sensitive. Never returns the matched text."""
    reasons = [reason for reason, pattern in PATTERNS if pattern.search(line)]
    emails = [m for m in EMAIL.finditer(line) if not IMAGE_SCALE.fullmatch(m.group(1))]
    if any(m.group(1).lower() not in SAFE_EMAIL_DOMAINS for m in emails):
        reasons.append("email address")
    for m in SORT_CODE.finditer(line):
        code = m.group(0)
        if len(set(m.groups())) > 1 and code not in SAFE_SORT_CODES:
            reasons.append("UK sort code (use a synthetic one such as 11-22-33)")
    for m in ACCOUNT_NUMBER.finditer(line):
        digits = m.group(1)
        if len(set(digits)) > 2 and digits not in {"12345678", "87654321"}:
            reasons.append("bank account number")
    for m in CARD.finditer(line):
        digits = "".join(m.group(i) for i in (1, 3, 4, 5))
        if len(set(digits)) > 2 and _luhn(digits):
            reasons.append("card number")
    lowered = line.lower()
    reasons += [f"private term from {PRIVATE_TERMS_FILE}" for t in terms if t in lowered]
    return list(dict.fromkeys(reasons))


def scan(paths: Iterable[Path], root: Path = ROOT) -> list[Finding]:
    findings: list[Finding] = []
    terms = private_terms(root)
    for path in paths:
        reason = forbidden_name(path, root)
        if reason:
            findings.append(Finding(path, 0, reason))
            continue
        try:
            if path.stat().st_size > MAX_BYTES:
                continue
            data = path.read_bytes()
        except OSError:
            continue
        if b"\x00" in data:
            continue
        text = data.decode("utf-8", "replace")
        for number, line in enumerate(text.splitlines(), start=1):
            for reason in line_findings(line, terms):
                if reason.startswith("hard-coded credential") and _is_test_file(path):
                    continue  # tests use throwaway passwords on purpose
                findings.append(Finding(path, number, reason))
    return findings


def format_finding(finding: Finding, root: Path | None = None) -> str:
    path = finding.path
    if root is not None:
        try:
            path = path.relative_to(root)
        except ValueError:
            pass
    where = f"{path}:{finding.line}" if finding.line else str(path)
    return f"{where}: {finding.reason}"


def git_files(root: Path) -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=root,
        capture_output=True,
        check=True,
    ).stdout
    return [root / name for name in out.decode().split("\0") if name]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--files", nargs="*", type=Path)
    args = parser.parse_args(argv)
    files = args.files if args.files else git_files(args.root)
    findings = scan(files, args.root)
    for finding in findings:
        print(format_finding(finding, args.root))
    if findings:
        print(f"{len(findings)} problem(s) found", file=sys.stderr)
        return 1
    print(f"secret scan clean ({len(files)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
