"""Refuse state-changing requests that a browser says came from another site.

Browsers attach an `Origin` header to every cross-site POST, PUT, PATCH and DELETE (and to most
same-site ones). The session cookie is SameSite=Strict and every write needs the CSRF token, so
this is a third layer, and the only one that also covers sign-in itself (login CSRF: a hostile
page signing the victim in as the attacker). A request with no Origin (curl, tests, old
clients) is left to the other two layers.
"""

from urllib.parse import urlsplit

from starlette.types import ASGIApp, Receive, Scope, Send

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class SameOriginWritesMiddleware:
    def __init__(self, app: ASGIApp, allowed_hosts: list[str]) -> None:
        self.app = app
        self.allowed = {h.lower() for h in allowed_hosts}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] not in SAFE_METHODS:
            origin = dict(scope["headers"]).get(b"origin")
            if origin is not None and not self._ok(origin.decode("latin-1")):
                body = b'{"detail":"Cross-site request refused"}'
                await send(
                    {
                        "type": "http.response.start",
                        "status": 403,
                        "headers": [
                            (b"content-type", b"application/json"),
                            (b"content-length", str(len(body)).encode()),
                        ],
                    }
                )
                await send({"type": "http.response.body", "body": body})
                return
        await self.app(scope, receive, send)

    def _ok(self, origin: str) -> bool:
        if "*" in self.allowed:
            return True
        host = urlsplit(origin).hostname  # "null" and junk give None: refused
        return host is not None and host.lower() in self.allowed
