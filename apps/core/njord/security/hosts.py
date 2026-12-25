"""Which host names Njord answers to: the configured ones, plus this computer's home address while
sharing is on (it changes with the network, so the list is live). Used by the Host check and by the
Origin check on writes (njord/security/origin.py)."""

from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send


def _name(host: str) -> str:
    """The host without its port: `localhost:8090` -> `localhost`, `[::1]:443` -> `::1`."""
    host = host.strip().lower()
    if host.startswith("["):
        return host[1 : host.index("]")] if "]" in host else host
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


class HostPolicy:
    def __init__(self, fixed: list[str]) -> None:
        self._fixed = {_name(h) for h in fixed}
        self._live: set[str] = set()

    def allows(self, host: str) -> bool:
        if "*" in self._fixed:
            return True
        name = _name(host)
        return name in self._fixed or name in self._live

    def add(self, host: str) -> None:
        self._live.add(_name(host))

    def discard(self, host: str) -> None:
        self._live.discard(_name(host))


class TrustedHostsMiddleware:
    """Starlette's TrustedHostMiddleware, reading a live HostPolicy instead of a fixed list."""

    def __init__(self, app: ASGIApp, policy: HostPolicy) -> None:
        self.app = app
        self.policy = policy

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            host = dict(scope["headers"]).get(b"host", b"").decode("latin-1")
            if not self.policy.allows(host):
                response = PlainTextResponse("Invalid host header", status_code=400)
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
