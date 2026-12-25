"""Sharing on the home network: on only when asked, only at home, and following the address."""

import asyncio
import socket
import ssl
from datetime import UTC, datetime
from pathlib import Path

from cryptography import x509
from fastapi.testclient import TestClient

from njord.db import session_scope
from njord.security.hosts import HostPolicy
from njord.sharing.certs import issue_server_cert, load_or_make_authority
from njord.sharing.listeners import Listeners, start_uvicorn
from njord.sharing.network import HomeNetwork
from njord.sharing.state import sharing_settings, turn_off, turn_on

ROUTER = "02:00:5e:10:00:01"
HOME = HomeNetwork("192.168.1.20", 24, ROUTER)
NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


class FakeServers:
    """Records what Listeners asks to start, without binding anything."""

    def __init__(self):
        self.running: list[tuple[str, int, Path]] = []
        self.stopped = 0

    async def start(self, address, port, certfile, keyfile):
        entry = (address, port, Path(certfile))
        self.running.append(entry)
        outer = self

        class Running:
            async def stop(self):
                outer.running.remove(entry)
                outer.stopped += 1

        return Running()


def listeners(app, tmp_path, network):
    fake = FakeServers()
    box = {"net": network}
    lis = Listeners(
        app,
        tmp_path / "sharing",
        network=lambda: box["net"],
        start=fake.start,
        name="mac",
        now=lambda: NOW,
    )
    return lis, fake, box


def apply(app, lis):
    with session_scope(app.state.engine) as s:
        return asyncio.run(lis.apply(s))


def test_host_policy_ignores_ports_and_follows_the_live_address():
    policy = HostPolicy(["localhost", "127.0.0.1"])
    assert policy.allows("localhost:8090") and policy.allows("127.0.0.1")
    assert not policy.allows("192.168.1.20:8443")
    policy.add("192.168.1.20")
    assert policy.allows("192.168.1.20:8443")
    policy.discard("192.168.1.20")
    assert not policy.allows("192.168.1.20")
    assert HostPolicy(["*"]).allows("anything")
    assert policy.allows("[::1]:443") is False
    policy.add("::1")
    assert policy.allows("[::1]:443")


def test_host_and_origin_checks_follow_the_live_address(app):
    c = TestClient(app, base_url="https://192.168.1.20:8443")
    assert c.get("/api/meta/health").status_code == 400  # not an allowed host yet
    app.state.host_policy.add("192.168.1.20")
    assert c.get("/api/meta/health").status_code == 200
    r = c.post(
        "/api/auth/login",
        json={"username": "x", "password": "y"},
        headers={"Origin": "https://192.168.1.20:8443"},
    )
    assert r.status_code != 403  # the Origin is this host now (401 for the wrong password)
    app.state.host_policy.discard("192.168.1.20")
    assert c.get("/api/meta/health").status_code == 400


def test_the_sharing_switch_and_home_are_kept(app):
    with session_scope(app.state.engine) as s:
        assert sharing_settings(s).on is False and sharing_settings(s).home is None
        turn_on(s, HOME)
    with session_scope(app.state.engine) as s:
        assert sharing_settings(s).on is True and sharing_settings(s).home == HOME
        turn_off(s)
    with session_scope(app.state.engine) as s:
        assert sharing_settings(s).on is False and sharing_settings(s).home == HOME


def test_sharing_is_off_until_turned_on(app, tmp_path):
    lis, fake, _ = listeners(app, tmp_path, HOME)
    assert apply(app, lis).state == "off"
    assert fake.running == []


def test_sharing_listens_on_the_home_address_with_the_authoritys_certificate(app, tmp_path):
    lis, fake, _ = listeners(app, tmp_path, HOME)
    with session_scope(app.state.engine) as s:
        turn_on(s, HOME)
    status = apply(app, lis)
    assert status.state == "on" and status.address == "192.168.1.20"
    assert status.url == "https://192.168.1.20:8443" and status.address_changed is False
    assert status.fingerprint and len(status.fingerprint) == 9
    [(address, port, certfile)] = fake.running
    assert (address, port) == ("192.168.1.20", 8443)
    leaf = x509.load_pem_x509_certificate(certfile.read_bytes())
    sans = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert "192.168.1.20" in {str(v) for v in sans.get_values_for_type(x509.IPAddress)}
    assert app.state.host_policy.allows("192.168.1.20:8443")
    assert apply(app, lis).state == "on" and len(fake.running) == 1  # nothing restarted


def test_sharing_pauses_away_from_home_and_listens_on_nothing(app, tmp_path):
    lis, fake, box = listeners(app, tmp_path, HOME)
    with session_scope(app.state.engine) as s:
        turn_on(s, HOME)
    apply(app, lis)
    box["net"] = HomeNetwork("192.168.1.57", 24, "02:00:5e:99:99:99")  # a café, same range
    status = apply(app, lis)
    assert status.state == "paused" and status.url is None
    assert fake.running == [] and fake.stopped == 1
    assert not app.state.host_policy.allows("192.168.1.20")
    box["net"] = None  # no network, or it cannot be read
    assert apply(app, lis).state == "paused"
    box["net"] = HOME  # back home
    assert apply(app, lis).state == "on" and len(fake.running) == 1


def test_an_address_change_reissues_the_certificate_and_moves_the_allowed_host(app, tmp_path):
    lis, fake, box = listeners(app, tmp_path, HOME)
    with session_scope(app.state.engine) as s:
        turn_on(s, HOME)
    apply(app, lis)
    box["net"] = HomeNetwork("192.168.1.31", 24, ROUTER)  # DHCP gave another address
    status = apply(app, lis)
    assert status.state == "on" and status.address == "192.168.1.31"
    assert status.address_changed is True
    [(address, _, certfile)] = fake.running
    assert address == "192.168.1.31"
    leaf = x509.load_pem_x509_certificate(certfile.read_bytes())
    ips = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert {str(v) for v in ips.get_values_for_type(x509.IPAddress)} == {"192.168.1.31"}
    assert app.state.host_policy.allows("192.168.1.31")
    assert not app.state.host_policy.allows("192.168.1.20")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_the_real_listener_serves_https_and_stops(app, tmp_path):
    ca = load_or_make_authority(tmp_path, "mac", NOW)
    cert, key = issue_server_cert(ca, "127.0.0.1", "mac.local", datetime.now(UTC))
    (tmp_path / "s.pem").write_bytes(cert)
    (tmp_path / "s.key").write_bytes(key)
    port = free_port()

    async def run():
        running = await start_uvicorn(
            app, "127.0.0.1", port, tmp_path / "s.pem", tmp_path / "s.key"
        )
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        reader, writer = await asyncio.open_connection("127.0.0.1", port, ssl=ctx)
        writer.write(
            b"GET /api/meta/health HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"
        )
        await writer.drain()
        first = await reader.readline()
        writer.close()
        await running.stop()
        return first

    assert b"200" in asyncio.run(run())
    with socket.socket() as s:
        assert s.connect_ex(("127.0.0.1", port)) != 0  # nothing listens any more


def test_a_port_already_in_use_is_an_error_not_the_end_of_njord(app, tmp_path):
    """uvicorn exits the process when it cannot bind; sharing must turn that into an error."""
    ca = load_or_make_authority(tmp_path, "mac", NOW)
    cert, key = issue_server_cert(ca, "127.0.0.1", "mac.local", datetime.now(UTC))
    (tmp_path / "s.pem").write_bytes(cert)
    (tmp_path / "s.key").write_bytes(key)

    async def run():
        with socket.socket() as held:
            held.bind(("127.0.0.1", 0))
            held.listen()
            port = held.getsockname()[1]
            try:
                await start_uvicorn(app, "127.0.0.1", port, tmp_path / "s.pem", tmp_path / "s.key")
            except OSError:
                await asyncio.sleep(0)  # the loop is still alive
                return "refused"
        return "started"

    assert asyncio.run(run()) == "refused"


def test_the_watch_fails_closed_and_carries_on_after_an_error(app, tmp_path):
    lis, fake, box = listeners(app, tmp_path, HOME)
    with session_scope(app.state.engine) as s:
        turn_on(s, HOME)
    apply(app, lis)
    assert fake.running

    def broken():
        raise RuntimeError("anything at all")

    box["net"] = None
    lis._network = broken
    with session_scope(app.state.engine) as s:
        status = asyncio.run(lis.check(s))
    assert status.state == "paused" and fake.running == []
    lis._network = lambda: HOME
    with session_scope(app.state.engine) as s:
        assert asyncio.run(lis.check(s)).state == "on"


def test_the_local_name_is_plain_ascii_for_any_computer_name(monkeypatch):
    from njord.sharing import listeners as module

    monkeypatch.setattr(module.socket, "gethostname", lambda: "Víctor's MacBook")
    name = module.local_name()
    assert name.isascii() and name.endswith(".local")
    x509.DNSName(name)  # a certificate can carry it
