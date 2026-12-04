import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "scan_secrets.py"


@pytest.fixture(scope="module")
def scanner():
    spec = importlib.util.spec_from_file_location("scan_secrets", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve annotations through sys.modules
    spec.loader.exec_module(module)
    return module


def write(tmp_path, name, text):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_detects_private_key_headers_and_token_shapes(scanner, tmp_path):
    header = "-----BEGIN " + "RSA PRIVATE KEY-----"
    aws = "AKIA" + "ABCDEFGHIJKLMNOP"
    gh = "ghp_" + "a" * 36
    paths = [
        write(tmp_path, "a.txt", f"x\n{header}\nabc"),
        write(tmp_path, "b.py", f'KEY = "{aws}"'),
        write(tmp_path, "c.md", f"token {gh}"),
    ]
    found = scanner.scan(paths, tmp_path)
    assert {f.path.name for f in found} == {"a.txt", "b.py", "c.md"}
    assert all(f.line >= 1 and f.reason for f in found)


def test_findings_never_contain_the_secret_itself(scanner, tmp_path):
    secret = "ghp_" + "b" * 36
    found = scanner.scan([write(tmp_path, "x.txt", secret)], tmp_path)
    assert found and secret not in repr(found) and secret not in scanner.format_finding(found[0])


def test_flags_files_that_must_never_be_committed(scanner, tmp_path):
    names = [
        ".env",
        "apps/core/.env.production",
        "data/njord.db",
        "keys/app.pem",
        "x.sqlite3",
        "id.key",
    ]
    paths = [write(tmp_path, n, "harmless") for n in names]
    found = scanner.scan(paths, tmp_path)
    assert {f.path.relative_to(tmp_path).as_posix() for f in found} == set(names)


def test_allows_the_example_env_and_ordinary_files(scanner, tmp_path):
    paths = [
        write(tmp_path, ".env.example", "NJORD_DB_PATH=data/njord.db\n"),
        write(tmp_path, "README.md", "Nothing secret here"),
        write(tmp_path, "src/app.py", "print('hi')"),
    ]
    assert scanner.scan(paths, tmp_path) == []


def test_skips_binary_and_oversized_files(scanner, tmp_path):
    binary = tmp_path / "img.bin"
    binary.write_bytes(b"\x00\x01\x02" + b"ghp_" + b"c" * 36)
    big = write(tmp_path, "big.txt", ("a" * 1000 + "\n") * 2000)
    assert scanner.scan([binary, big], tmp_path) == []


def test_main_exits_non_zero_on_findings_and_zero_when_clean(
    scanner, tmp_path, monkeypatch, capsys
):
    write(tmp_path, "clean.txt", "ok")
    assert scanner.main(["--root", str(tmp_path), "--files", str(tmp_path / "clean.txt")]) == 0
    bad = write(tmp_path, "bad.txt", "ghp_" + "d" * 36)
    assert scanner.main(["--root", str(tmp_path), "--files", str(bad)]) == 1
    assert "bad.txt" in capsys.readouterr().out


def test_flags_personal_and_financial_data_shapes(scanner, tmp_path):
    cases = {
        "mail.md": "write to jane.doe" + "@realbank.co.uk please",
        "sort.md": "pay to 40-47" + "-84 now",
        "acct.md": "Account number 3192" + "6819",
        "card.md": "card 4539 1488 " + "0343 6467",
        "iban.md": "GB29 NWBK 6016 " + "1331 9268 19",
        "jwt.md": "ey" + "JhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghij",
        "path.md": "see /Us" + "ers/jane/Documents/statement",
        "cred.py": "PASSWORD = " + '"hunter2hunter2hunter2"',
    }
    paths = [write(tmp_path, n, t) for n, t in cases.items()]
    found = scanner.scan(paths, tmp_path)
    assert {f.path.name for f in found} == set(cases)


def test_allows_the_synthetic_values_the_tests_use(scanner, tmp_path):
    text = (
        "Sort code 11-22-33 Account number 12345678, 20-00-00 11111111, 99-88-77 87654321\n"
        "mail alex@example.com, noreply@anthropic.com; id 1700000000000; 9_007_199_254_740_991\n"
        "card 4111 1111 1111 1111\n"
    )
    assert scanner.scan([write(tmp_path, "ok.md", text)], tmp_path) == []


def test_statement_files_are_blocked_unless_they_are_synthetic_fixtures(scanner, tmp_path):
    bad = [write(tmp_path, n, "x") for n in ("a.pdf", "docs/b.csv", "c.xlsx", "data/d.txt")]
    good = [write(tmp_path, "apps/core/tests/fixtures/synthetic/ok.csv", "a,b\n")]
    assert {f.path.name for f in scanner.scan(bad + good, tmp_path)} == {
        "a.pdf",
        "b.csv",
        "c.xlsx",
        "d.txt",
    }


def test_private_terms_file_catches_your_own_names_without_publishing_them(scanner, tmp_path):
    write(tmp_path, ".njord-private-terms", "# my terms\nJane Q Public\n")
    hit = write(tmp_path, "notes.md", "Prepared for jane q public.")
    miss = write(tmp_path, "other.md", "Nothing here")
    found = scanner.scan([hit, miss], tmp_path)
    assert [f.path.name for f in found] == ["notes.md"]
    assert "jane" not in scanner.format_finding(found[0]).lower()


def test_image_scale_suffixes_are_not_email_addresses(scanner, tmp_path):
    text = '"icons/128x128@2x.png", "logo@3x.jpg", "hero@2x.webp"\n'
    assert scanner.scan([write(tmp_path, "icons.json", text)], tmp_path) == []
    address = "alex" + "@" + "2x.co.uk"  # built here so this file passes the scan itself
    flagged = scanner.scan([write(tmp_path, "contact.md", f"write to {address}\n")], tmp_path)
    assert any("email" in str(f) for f in flagged)
