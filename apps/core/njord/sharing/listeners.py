"""The HTTPS listener on the home network, run beside the loopback server in the desktop app.

It listens only while sharing is on and this computer is on the network sharing was turned on in;
anywhere else nothing listens. When the home address changes (DHCP), the server certificate is
reissued for the new address and the allowed host moves with it.
"""

import asyncio
import logging
import os
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Protocol

import uvicorn
from fastapi import FastAPI
from sqlalchemy.orm import Session
from starlette.types import ASGIApp

from njord.sharing.certs import fingerprint, issue_server_cert, load_or_make_authority
from njord.sharing.network import HomeNetwork, current_network, same_home
from njord.sharing.state import sharing_settings

log = logging.getLogger("njord.sharing")

SHARING_PORT = 8443
PAIRING_PORT = 8444
SERVER_CERT, SERVER_KEY = "server.pem", "server.key"


class Running(Protocol):
    async def stop(self) -> None: ...


Starter = Callable[[str, int, Path, Path], Awaitable[Running]]
PlainStarter = Callable[[ASGIApp, str, int], Awaitable[Running]]


@dataclass(frozen=True)
class SharingStatus:
    state: Literal["off", "on", "paused", "unavailable"]
    address: str | None = None
    url: str | None = None
    address_changed: bool = False
    fingerprint: str | None = None


class _Uvicorn:
    def __init__(self, server: uvicorn.Server, task: asyncio.Task) -> None:
        self._server, self._task = server, task

    async def stop(self) -> None:
        self._server.should_exit = True
        await self._task


async def start_uvicorn(
    app: ASGIApp, address: str, port: int, certfile: Path | None, keyfile: Path | None
):
    """Serve `app` on address:port, over HTTPS when given a certificate (no lifespan: the loopback
    server owns it)."""
    config = uvicorn.Config(
        app,
        host=address,
        port=port,
        ssl_certfile=str(certfile) if certfile else None,
        ssl_keyfile=str(keyfile) if keyfile else None,
        lifespan="off",
        log_level="warning",
        server_header=False,
    )
    server = uvicorn.Server(config)

    async def serve() -> None:
        try:
            await server.serve()
        except SystemExit:  # uvicorn ends the whole process when it cannot bind: not here
            raise OSError(f"could not listen on {address}:{port}") from None

    task = asyncio.create_task(serve())
    while not server.started:
        if task.done():
            task.result()  # raises what stopped it (the port is taken, say)
            raise OSError(f"could not listen on {address}:{port}")
        await asyncio.sleep(0.02)
    return _Uvicorn(server, task)


def local_name() -> str:
    base = socket.gethostname().split(".")[0].lower()
    # ASCII only: a certificate's DNS name cannot carry "í" or "æ".
    clean = "".join(c if (c.isascii() and c.isalnum()) or c == "-" else "-" for c in base)
    clean = clean.strip("-")
    return f"{clean or 'njord'}.local"


class Listeners:
    def __init__(
        self,
        app: FastAPI,
        folder: Path,
        network: Callable[[], HomeNetwork | None] = current_network,
        port: int = SHARING_PORT,
        start: Starter | None = None,
        start_plain: PlainStarter | None = None,
        name: str | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.app, self.folder, self.port = app, folder, port
        self._network, self._now = network, now
        self._start = start or (lambda a, p, c, k: start_uvicorn(app, a, p, c, k))
        self._start_plain = start_plain or (
            lambda asgi, a, p: start_uvicorn(asgi, a, p, None, None)
        )
        self._pairing: Running | None = None
        self._pairing_timer: asyncio.Task | None = None
        self._name = name or local_name()
        self._running: Running | None = None
        self._address: str | None = None
        self._status = SharingStatus("off")
        self._lock = asyncio.Lock()

    def status(self) -> SharingStatus:
        return self._status

    @property
    def name(self) -> str:
        return self._name

    def network_now(self) -> HomeNetwork | None:
        return self._network()

    async def open_pairing(self, asgi: ASGIApp, seconds: float) -> None:
        """The plain-HTTP pairing page on the home address, for `seconds` at most."""
        await self.close_pairing()
        if self._address is None:
            raise RuntimeError("sharing is not on")
        self._pairing = await self._start_plain(asgi, self._address, PAIRING_PORT)
        self._pairing_timer = asyncio.create_task(self._close_after(seconds))

    async def _close_after(self, seconds: float) -> None:
        await asyncio.sleep(seconds)
        self._pairing_timer = None  # this task: do not cancel itself
        await self.close_pairing()

    async def close_pairing(self) -> None:
        if self._pairing_timer is not None:
            self._pairing_timer.cancel()
            self._pairing_timer = None
        if self._pairing is not None:
            running, self._pairing = self._pairing, None
            await running.stop()

    async def _stop(self) -> None:
        await self.close_pairing()
        if self._running is not None:
            await self._running.stop()
            self._running = None
        if self._address is not None:
            self.app.state.host_policy.discard(self._address)
            self._address = None

    async def apply(self, s: Session) -> SharingStatus:
        """Bring the listener in line with the switch and the network now."""
        async with self._lock:
            settings = sharing_settings(s)
            if not settings.on:
                await self._stop()
                self._status = SharingStatus("off")
                return self._status
            net = await asyncio.to_thread(self._network)
            if net is None or settings.home is None or not same_home(settings.home, net):
                await self._stop()
                self._status = SharingStatus("paused")
                return self._status
            ca = load_or_make_authority(self.folder, self._name, self._now())
            changed = net.address != settings.home.address
            if self._running is None or self._address != net.address:
                await self._stop()
                cert, key = issue_server_cert(ca, net.address, self._name, self._now())
                certfile, keyfile = self.folder / SERVER_CERT, self.folder / SERVER_KEY
                certfile.write_bytes(cert)
                fd = os.open(keyfile, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "wb") as f:
                    f.write(key)
                self._running = await self._start(net.address, self.port, certfile, keyfile)
                self._address = net.address
                self.app.state.host_policy.add(net.address)
            self._status = SharingStatus(
                "on",
                address=net.address,
                url=f"https://{net.address}:{self.port}",
                address_changed=changed,
                fingerprint=fingerprint(ca.cert_pem),
            )
            return self._status

    async def check(self, s: Session) -> SharingStatus:
        """`apply`, failing closed: whatever goes wrong, nothing is left listening."""
        try:
            return await self.apply(s)
        except Exception as exc:  # noqa: BLE001 - any failure must stop sharing, not the watch
            log.warning("sharing check failed (%s): not listening", type(exc).__name__)
            await self.stop_all()
            self._status = SharingStatus("paused")
            return self._status

    async def run_watch(self, get_session: Callable, every: float = 30) -> None:
        """Check the switch and the network every `every` seconds, for as long as the app runs."""
        while True:
            with get_session() as s:
                await self.check(s)
            await asyncio.sleep(every)

    async def stop_all(self) -> None:
        async with self._lock:
            await self._stop()
