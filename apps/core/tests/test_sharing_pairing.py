"""Adding a device: a short-lived code in a QR, a guided page per platform that installs the home
authority, and the host routes that turn sharing on and open the page."""

import plistlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

from api_helpers import audit_actions
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from fastapi.testclient import TestClient

from njord.security.ratelimit import LoginRateLimiter
from njord.sharing.certs import load_or_make_authority, spki_pin
from njord.sharing.listeners import Listeners
from njord.sharing.network import HomeNetwork
from njord.sharing.pairing import PairingWindow, make_pairing_app, mobileconfig, platform_of

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 Mobile Safari"
ANDROID = "Mozilla/5.0 (Linux; Android 16; Pixel 9) AppleWebKit/537.36 Chrome/140.0 Mobile Safari"
MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 15_6) AppleWebKit/605.1.15 Version/26.0 Safari"
WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/140.0 Edg/140.0"
ALL = {"iphone", "android", "mac", "windows"}
HOME = HomeNetwork("192.168.1.20", 24, "02:00:5e:10:00:01")
TOKEN = "t" * 64
HOST = {"X-Njord-Host": TOKEN}


class Clock:
    def __init__(self):
        self.now = NOW

    def __call__(self):
        return self.now


def pairing(tmp_path, platforms=ALL):
    clock = Clock()
    window = PairingWindow(now=clock)
    code = window.open()
    ca = load_or_make_authority(tmp_path, "mac", NOW)
    app = make_pairing_app(
        window,
        ca,
        open_url="https://192.168.1.20:8443",
        platforms=platforms,
        limiter=LoginRateLimiter(max_attempts=5, window_seconds=300),
    )
    return TestClient(app), code, clock, ca


def test_platforms_are_recognised_from_the_browser():
    assert platform_of(IPHONE) == "iphone"
    assert platform_of(ANDROID) == "android"
    assert platform_of(MAC) == "mac"
    assert platform_of(WINDOWS) == "windows"
    assert platform_of("curl/8") == "other"


def test_pairing_page_needs_a_live_code_and_expires_after_ten_minutes(tmp_path):
    c, code, clock, _ = pairing(tmp_path)
    page = c.get(f"/pair/{code}", headers={"User-Agent": IPHONE})
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    assert "default-src 'self'" in page.headers["content-security-policy"]
    assert "<script" not in page.text
    clock.now = NOW + timedelta(seconds=601)
    gone = c.get(f"/pair/{code}", headers={"User-Agent": IPHONE})
    assert gone.status_code == 404 and "open Add a device again" in gone.text


def test_guessing_codes_is_rate_limited(tmp_path):
    c, code, _, _ = pairing(tmp_path)
    for _ in range(5):
        assert c.get("/pair/AAAA-BBBB").status_code == 404
    assert c.get("/pair/AAAA-BBBB").status_code == 429
    assert c.get(f"/pair/{code}").status_code == 429  # the same device waits too


def test_each_platform_gets_its_own_steps_and_the_right_download(tmp_path):
    c, code, _, ca = pairing(tmp_path)
    der = x509.load_pem_x509_certificate(ca.cert_pem).public_bytes(serialization.Encoding.DER)
    iphone = c.get(f"/pair/{code}", headers={"User-Agent": IPHONE}).text
    assert f"/pair/{code}/njord.mobileconfig" in iphone and "Certificate Trust Settings" in iphone
    android = c.get(f"/pair/{code}", headers={"User-Agent": ANDROID}).text
    assert f"/pair/{code}/njord.crt" in android and "CA certificate" in android
    assert "https://192.168.1.20:8443" in iphone and "https://192.168.1.20:8443" in android
    profile = c.get(f"/pair/{code}/njord.mobileconfig")
    assert profile.headers["content-type"] == "application/x-apple-aspen-config"
    payload = plistlib.loads(profile.content)["PayloadContent"][0]
    assert payload["PayloadType"] == "com.apple.security.root" and payload["PayloadContent"] == der
    crt = c.get(f"/pair/{code}/njord.crt")
    assert crt.headers["content-type"] == "application/x-x509-ca-cert" and crt.content == der
    assert c.get("/pair/style.css").status_code == 200


def test_a_platform_left_out_gets_no_download(tmp_path):
    c, code, _, _ = pairing(tmp_path, platforms={"android", "mac", "windows"})
    page = c.get(f"/pair/{code}", headers={"User-Agent": IPHONE}).text
    assert "njord.mobileconfig" not in page and "Njord app" in page


def test_the_profile_names_the_household_authority(tmp_path):
    ca = load_or_make_authority(tmp_path, "mac", NOW)
    profile = plistlib.loads(mobileconfig(ca.cert_pem, "Njord at home"))
    assert profile["PayloadType"] == "Configuration"
    assert profile["PayloadIdentifier"].startswith("local.njord.")
    assert profile["PayloadDisplayName"] == "Njord at home"


class FakeServers:
    def __init__(self):
        self.running: list[tuple[str, int]] = []

    async def start(self, address, port, *_):
        entry = (address, port)
        self.running.append(entry)
        outer = self

        class Running:
            async def stop(self):
                outer.running.remove(entry)

        return Running()


def host(app, tmp_path, net=HOME):
    servers = FakeServers()
    box = {"net": net}
    app.state.settings.host_token = TOKEN
    app.state.listeners = Listeners(
        app,
        tmp_path / "sharing",
        network=lambda: box["net"],
        start=servers.start,
        start_plain=lambda asgi, address, port: servers.start(address, port),
        name="mac",
    )
    return servers, box


def test_turning_sharing_on_records_this_network_and_off_stops_it(app, tmp_path):
    servers, _ = host(app, tmp_path)
    with TestClient(app, client=("127.0.0.1", 5000)) as c:
        assert c.get("/api/host/sharing", headers=HOST).json()["state"] == "off"
        on = c.put("/api/host/sharing", headers=HOST, json={"on": True}).json()
        assert on["state"] == "on" and on["url"] == "https://192.168.1.20:8443"
        assert servers.running == [("192.168.1.20", 8443)]
        off = c.put("/api/host/sharing", headers=HOST, json={"on": False}).json()
        assert off["state"] == "off" and servers.running == []
    assert {"sharing.on", "sharing.off"} <= set(audit_actions(app))


def test_sharing_cannot_be_turned_on_without_a_readable_network(app, tmp_path):
    host(app, tmp_path, net=None)
    with TestClient(app, client=("127.0.0.1", 5000)) as c:
        r = c.put("/api/host/sharing", headers=HOST, json={"on": True})
        assert r.status_code == 409


def test_sharing_is_unavailable_outside_the_desktop_app(app):
    app.state.settings.host_token = TOKEN
    with TestClient(app, client=("127.0.0.1", 5000)) as c:
        assert c.get("/api/host/sharing", headers=HOST).json()["state"] == "unavailable"


def test_pairing_opens_only_while_sharing_is_on_and_stops_listening_when_closed(app, tmp_path):
    servers, _ = host(app, tmp_path)
    with TestClient(app, client=("127.0.0.1", 5000)) as c:
        assert c.post("/api/host/pairing", headers=HOST).status_code == 409
        c.put("/api/host/sharing", headers=HOST, json={"on": True})
        opened = c.post("/api/host/pairing", headers=HOST)
        assert opened.status_code == 200
        assert ("192.168.1.20", 8444) in servers.running
        assert c.delete("/api/host/pairing", headers=HOST).status_code == 204
        assert ("192.168.1.20", 8444) not in servers.running


def test_the_qr_carries_the_url_and_the_pin(app, tmp_path):
    host(app, tmp_path)
    with TestClient(app, client=("127.0.0.1", 5000)) as c:
        c.put("/api/host/sharing", headers=HOST, json={"on": True})
        body = c.post("/api/host/pairing", headers=HOST).json()
    ca = load_or_make_authority(tmp_path / "sharing", "mac", NOW)
    assert body["url"].startswith("http://192.168.1.20:8444/pair/")
    assert body["pin"] == "sha256/" + spki_pin(ca.cert_pem)
    assert body["qr_payload"] == body["url"] + "#pin=" + body["pin"]
    assert body["qr_svg"].lstrip().startswith(("<?xml", "<svg"))
    assert len(body["fingerprint"]) == 9
    assert datetime.fromisoformat(body["expires_at"]) > datetime.now(UTC)


def test_reset_makes_a_new_authority_and_turns_sharing_off(app, tmp_path):
    host(app, tmp_path)
    with TestClient(app, client=("127.0.0.1", 5000)) as c:
        c.put("/api/host/sharing", headers=HOST, json={"on": True})
        before = Path(tmp_path / "sharing" / "ca.pem").read_bytes()
        assert c.post("/api/host/sharing/reset", headers=HOST).status_code == 204
        assert c.get("/api/host/sharing", headers=HOST).json()["state"] == "off"
        c.put("/api/host/sharing", headers=HOST, json={"on": True})
        assert Path(tmp_path / "sharing" / "ca.pem").read_bytes() != before
    assert "sharing.reset" in audit_actions(app)


def test_the_page_links_use_the_stored_code_not_the_request_text(tmp_path):
    c, code, _, _ = pairing(tmp_path)
    page = c.get(f'/pair/{code}"<>', headers={"User-Agent": ANDROID}).text
    assert '"<>' not in page and f"/pair/{code}/njord.crt" in page


def test_sharing_says_why_when_its_port_is_taken(app, tmp_path):
    host(app, tmp_path)

    async def taken(*_):
        raise OSError("address already in use")

    app.state.listeners._start = taken
    with TestClient(app, client=("127.0.0.1", 5000)) as c:
        r = c.put("/api/host/sharing", headers=HOST, json={"on": True})
        assert r.status_code == 409 and "8443" in r.json()["detail"]
        assert c.get("/api/host/sharing", headers=HOST).status_code == 200  # still running


def test_android_is_not_offered_browser_pairing_after_spike_b(tmp_path):
    """Spike B (2026-12-04): Android's Chrome honoured neither the address nor the name constraint
    of a user-installed authority, so trusting Njord's there could vouch for any site."""
    from njord.sharing.pairing import SUPPORTED_PLATFORMS

    assert "android" not in SUPPORTED_PLATFORMS
    window = PairingWindow()
    code = window.open()
    ca = load_or_make_authority(tmp_path, "mac", NOW)
    c = TestClient(make_pairing_app(window, ca, open_url="https://192.168.1.20:8443"))
    page = c.get(f"/pair/{code}", headers={"User-Agent": ANDROID}).text
    assert "njord.crt" not in page.split("Another kind of device?")[0]
    assert "Njord app" in page
