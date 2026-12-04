"""The household's own certificate authority, and the server certificate it signs.

The authority is name-constrained (critical) to home addresses and `.local` names, so a device that
trusts it can never be shown a certificate for any other site signed by it, even if the key on this
computer were stolen. Everything is made with `cryptography`; nothing here is custom cryptography.
"""

import base64
import hashlib
import ipaddress
import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

HOME_NETWORKS = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
AUTHORITY_DAYS = 3650
SERVER_DAYS = 397  # the longest any platform accepts for a server certificate
# Dated an hour back: a phone whose clock runs a little behind must not see "not yet valid".
BACKDATE = timedelta(hours=1)
CA_CERT, CA_KEY = "ca.pem", "ca.key"


@dataclass(frozen=True)
class Authority:
    cert_pem: bytes
    key_pem: bytes


def _write_private(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.chmod(path, 0o600)


def _make_authority(name: str, now: datetime) -> Authority:
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Njord at home ({name})"[:64])])
    permitted = [x509.IPAddress(ipaddress.ip_network(n)) for n in HOME_NETWORKS]
    permitted.append(x509.DNSName("local"))
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - BACKDATE)
        .not_valid_after(now - BACKDATE + timedelta(days=AUTHORITY_DAYS))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(True, False, False, False, False, True, True, False, False), critical=True
        )
        .add_extension(x509.NameConstraints(permitted, None), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return Authority(cert.public_bytes(serialization.Encoding.PEM), key_pem)


def load_or_make_authority(folder: Path, name: str, now: datetime) -> Authority:
    """The authority in `folder`, made the first time (its key readable only by this user)."""
    cert_path, key_path = folder / CA_CERT, folder / CA_KEY
    if cert_path.exists() and key_path.exists():
        return Authority(cert_path.read_bytes(), key_path.read_bytes())
    folder.mkdir(parents=True, exist_ok=True)
    authority = _make_authority(name, now)
    _write_private(key_path, authority.key_pem)
    cert_path.write_bytes(authority.cert_pem)
    return authority


def reset_authority(folder: Path) -> None:
    """Forget the authority: every device has to trust the new one again."""
    for name in (CA_CERT, CA_KEY):
        (folder / name).unlink(missing_ok=True)


def issue_server_cert(
    ca: Authority, ip: str, local_name: str, now: datetime
) -> tuple[bytes, bytes]:
    """A server certificate for this computer's home address and its `.local` name."""
    ca_cert = x509.load_pem_x509_certificate(ca.cert_pem)
    ca_key = serialization.load_pem_private_key(ca.key_pem, password=None)
    key = ec.generate_private_key(ec.SECP256R1())
    names = [x509.IPAddress(ipaddress.ip_address(ip)), x509.DNSName(local_name)]
    cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, local_name[:64])]))
        .issuer_name(ca_cert.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - BACKDATE)
        .not_valid_after(now - BACKDATE + timedelta(days=SERVER_DAYS))
        .add_extension(x509.SubjectAlternativeName(names), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(True, False, False, False, False, False, False, False, False),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_cert.public_key()),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256())
    )
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return cert.public_bytes(serialization.Encoding.PEM), key_pem


def spki_pin(cert_pem: bytes) -> str:
    """Base64 SHA-256 of the public key, as an app would pin it."""
    cert = x509.load_pem_x509_certificate(cert_pem)
    spki = cert.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return base64.b64encode(hashlib.sha256(spki).digest()).decode()


def fingerprint(cert_pem: bytes) -> str:
    """Eight characters a person can compare between two screens, e.g. `3FA2-9C01`."""
    der = x509.load_pem_x509_certificate(cert_pem).public_bytes(serialization.Encoding.DER)
    digest = hashlib.sha256(der).hexdigest().upper()
    return f"{digest[:4]}-{digest[4:8]}"
