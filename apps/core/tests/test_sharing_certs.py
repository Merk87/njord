"""The local authority that devices at home trust once, and the server certificate it signs."""

import ipaddress
import os
import stat
from datetime import UTC, datetime, timedelta

from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID
from cryptography.x509.verification import PolicyBuilder, Store, VerificationError

from njord.sharing.certs import (
    fingerprint,
    issue_server_cert,
    load_or_make_authority,
    reset_authority,
    spki_pin,
)

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
HOME = ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]


def cert(pem: bytes) -> x509.Certificate:
    return x509.load_pem_x509_certificate(pem)


def test_the_authority_is_name_constrained_to_home_addresses(tmp_path):
    ca = cert(load_or_make_authority(tmp_path, "Mac", NOW).cert_pem)
    nc = ca.extensions.get_extension_for_class(x509.NameConstraints)
    assert nc.critical
    permitted = {str(g.value) for g in nc.value.permitted_subtrees}
    assert permitted == {*HOME, "local"}
    assert nc.value.excluded_subtrees is None
    bc = ca.extensions.get_extension_for_class(x509.BasicConstraints)
    assert bc.critical and bc.value.ca and bc.value.path_length == 0
    assert isinstance(ca.public_key(), ec.EllipticCurvePublicKey)
    assert ca.public_key().curve.name == "secp256r1"
    assert ca.not_valid_after_utc - ca.not_valid_before_utc == timedelta(days=3650)
    assert "Mac" in ca.subject.rfc4514_string()


def test_the_key_is_readable_only_by_the_user(tmp_path):
    load_or_make_authority(tmp_path, "Mac", NOW)
    if os.name == "posix":
        assert stat.S_IMODE(os.stat(tmp_path / "ca.key").st_mode) == 0o600


def test_the_server_certificate_names_the_ip_and_the_local_name(tmp_path):
    ca = load_or_make_authority(tmp_path, "Mac", NOW)
    cert_pem, key_pem = issue_server_cert(ca, "192.168.1.20", "mac.local", NOW)
    leaf = cert(cert_pem)
    sans = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert set(sans) == {
        x509.IPAddress(ipaddress.ip_address("192.168.1.20")),
        x509.DNSName("mac.local"),
    }
    eku = leaf.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    assert list(eku) == [ExtendedKeyUsageOID.SERVER_AUTH]
    assert leaf.not_valid_after_utc - leaf.not_valid_before_utc <= timedelta(days=397)
    assert not leaf.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
    assert b"PRIVATE KEY" in key_pem
    # It verifies against the authority, constraints included.
    verifier = (
        PolicyBuilder()
        .store(Store([cert(ca.cert_pem)]))
        .time(NOW + timedelta(days=1))
        .build_server_verifier(x509.IPAddress(ipaddress.ip_address("192.168.1.20")))
    )
    verifier.verify(leaf, [])


def test_an_address_outside_home_ranges_cannot_be_vouched_for(tmp_path):
    ca = load_or_make_authority(tmp_path, "Mac", NOW)
    cert_pem, _ = issue_server_cert(ca, "8.8.8.8", "mac.local", NOW)
    verifier = (
        PolicyBuilder()
        .store(Store([cert(ca.cert_pem)]))
        .time(NOW + timedelta(days=1))
        .build_server_verifier(x509.IPAddress(ipaddress.ip_address("8.8.8.8")))
    )
    try:
        verifier.verify(cert(cert_pem), [])
    except VerificationError:
        return
    raise AssertionError("a certificate for a public address was accepted")


def test_the_authority_is_made_once_and_reused(tmp_path):
    first = load_or_make_authority(tmp_path, "Mac", NOW)
    again = load_or_make_authority(tmp_path, "Another name", NOW + timedelta(days=3))
    assert again == first
    reset_authority(tmp_path)
    assert not (tmp_path / "ca.pem").exists() and not (tmp_path / "ca.key").exists()
    assert load_or_make_authority(tmp_path, "Mac", NOW) != first


def test_spki_pin_and_fingerprint_are_stable(tmp_path):
    ca = load_or_make_authority(tmp_path, "Mac", NOW)
    pin = spki_pin(ca.cert_pem)
    assert pin == spki_pin(ca.cert_pem) and len(pin) == 44 and pin.endswith("=")
    words = fingerprint(ca.cert_pem)
    assert len(words) == 9 and words[4] == "-"
    assert all(c in "0123456789ABCDEF" for c in words.replace("-", ""))
    assert words == fingerprint(ca.cert_pem)


def test_certificates_start_an_hour_early_for_devices_whose_clock_is_behind(tmp_path):
    ca_pem = load_or_make_authority(tmp_path, "Mac", NOW).cert_pem
    assert cert(ca_pem).not_valid_before_utc == NOW - timedelta(hours=1)
    ca = load_or_make_authority(tmp_path, "Mac", NOW)
    leaf = cert(issue_server_cert(ca, "192.168.1.20", "mac.local", NOW)[0])
    assert leaf.not_valid_before_utc == NOW - timedelta(hours=1)
    assert leaf.not_valid_after_utc - leaf.not_valid_before_utc <= timedelta(days=397)
