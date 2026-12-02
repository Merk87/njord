import importlib.util
import json
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "enablebanking_list_banks.py"
APP_ID = "00000000-0000-4000-8000-000000000000"


@pytest.fixture(scope="module")
def tool():
    spec = importlib.util.spec_from_file_location("eb_list_banks", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def keypair():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public = private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return pem, public


@pytest.fixture
def key_file(tmp_path, keypair):
    path = tmp_path / f"{APP_ID}.pem"
    path.write_bytes(keypair[0])
    path.chmod(0o600)
    return path


def test_jwt_header_and_claims_match_the_documented_format(tool, keypair):
    pem, public = keypair
    token = tool.build_jwt(APP_ID, pem, now=1_800_000_000)
    header = jwt.get_unverified_header(token)
    assert header == {"typ": "JWT", "alg": "RS256", "kid": APP_ID}
    claims = jwt.decode(
        token,
        public,
        algorithms=["RS256"],
        audience="api.enablebanking.com",
        issuer="enablebanking.com",
        options={"verify_exp": False, "verify_iat": False},
    )
    assert claims["iat"] == 1_800_000_000 and claims["exp"] - claims["iat"] == 3600


def test_jwt_lifetime_is_capped_at_24_hours(tool, keypair):
    assert tool.build_jwt(APP_ID, keypair[0], now=1, ttl=86400)
    with pytest.raises(ValueError):
        tool.build_jwt(APP_ID, keypair[0], now=1, ttl=86401)
    with pytest.raises(ValueError):
        tool.build_jwt(APP_ID, keypair[0], now=1, ttl=0)


def test_main_saves_only_the_public_bank_list_and_never_prints_secrets(
    tool, key_file, tmp_path, capsys
):
    seen = {}

    def fake_fetch(url, token):
        seen.update(url=url, token=token)
        body = {
            "aspsps": [{"name": "Barclays", "country": "GB"}, {"name": "Monzo", "country": "GB"}]
        }
        return 200, json.dumps(body).encode()

    out = tmp_path / "out" / "banks.json"
    code = tool.main(
        ["--key", str(key_file), "--out", str(out)], fetch=fake_fetch, now=lambda: 1_800_000_000
    )
    captured = capsys.readouterr()
    assert code == 0
    assert seen["url"] == "https://api.enablebanking.com/aspsps?country=GB"
    assert jwt.get_unverified_header(seen["token"])["kid"] == APP_ID
    assert [b["name"] for b in json.loads(out.read_text())["aspsps"]] == ["Barclays", "Monzo"]
    assert "Barclays" in captured.out and "Monzo" in captured.out
    everything = captured.out + captured.err + out.read_text()
    assert seen["token"] not in everything
    assert "PRIVATE KEY" not in everything and "Bearer" not in everything


def test_main_reports_http_errors_without_leaking_the_token(tool, key_file, tmp_path, capsys):
    tokens = []

    def fake_fetch(url, token):
        tokens.append(token)
        return 401, b'{"message": "Invalid signature"}'

    out = tmp_path / "banks.json"
    code = tool.main(
        ["--key", str(key_file), "--out", str(out)], fetch=fake_fetch, now=lambda: 1_800_000_000
    )
    captured = capsys.readouterr()
    assert code == 1 and not out.exists()
    assert "401" in captured.err and "Invalid signature" in captured.err
    assert tokens[0] not in captured.out + captured.err and "Bearer" not in captured.err


def test_main_warns_when_the_key_file_is_readable_by_others(tool, key_file, tmp_path, capsys):
    key_file.chmod(0o644)
    tool.main(
        ["--key", str(key_file), "--out", str(tmp_path / "b.json")],
        fetch=lambda u, t: (200, b'{"aspsps": []}'),
        now=lambda: 1,
    )
    assert "chmod 600" in capsys.readouterr().err


def test_main_refuses_a_missing_key_cleanly(tool, tmp_path, capsys):
    code = tool.main(
        ["--key", str(tmp_path / "nope.pem")], fetch=lambda u, t: (200, b"{}"), now=lambda: 1
    )
    assert code == 1 and "key file" in capsys.readouterr().err.lower()
