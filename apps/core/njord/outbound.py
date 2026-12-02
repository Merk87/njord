"""The only way Njord talks to the internet: HTTPS GET to a pinned address, with hard limits.

Both callers (exchange rates, share prices) hand over the exact prefix they are allowed to reach.
This module refuses any other scheme or host, never follows a redirect (a redirect could point at
an internal address or downgrade to plain HTTP), checks the server's certificate with the system
trust store, caps the size of the answer and the total time taken (not just the time per read, so
a server that drips one byte at a time cannot hold a thread for ever), and reports every failure
as the same plain `FetchError` without echoing the URL or the server's words.
"""

import ssl
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Protocol
from urllib.parse import urlsplit

CHUNK = 64 * 1024


class FetchError(Exception):
    """The request was refused or failed; the message is safe to show and to log."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None  # urllib then raises HTTPError for the 3xx answer


class _Opener(Protocol):
    def open(self, request: urllib.request.Request, timeout: float | None = None): ...


def _default_opener() -> _Opener:
    context = ssl.create_default_context()  # verifies certificates and host names
    return urllib.request.build_opener(urllib.request.HTTPSHandler(context=context), _NoRedirect)


def check_url(url: str, prefix: str) -> None:
    """Raise unless `url` is HTTPS, has no credentials, and sits under `prefix` exactly."""
    parts = urlsplit(url)
    allowed = urlsplit(prefix)
    if (
        parts.scheme != "https"
        or allowed.scheme != "https"
        or parts.hostname is None
        or parts.hostname != allowed.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.port not in (None, 443)
        or not url.startswith(prefix)
    ):
        raise FetchError("refusing to call an unexpected address")


def fetch_text(
    url: str,
    *,
    prefix: str,
    max_bytes: int,
    timeout: float = 15,
    total_timeout: float = 30,
    headers: dict[str, str] | None = None,
    opener: _Opener | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> str:
    check_url(url, prefix)
    request = urllib.request.Request(url, headers=headers or {}, method="GET")  # noqa: S310
    started = clock()
    try:
        with (opener or _default_opener()).open(request, timeout=timeout) as response:
            declared = (getattr(response, "headers", None) or {}).get("Content-Length")
            if declared and declared.isdigit() and int(declared) > max_bytes:
                raise FetchError("the service answered with too much data")
            body = bytearray()
            while len(body) <= max_bytes:
                chunk = response.read(min(CHUNK, max_bytes + 1 - len(body)))
                if not chunk:
                    break
                body += chunk
                if clock() - started > total_timeout:
                    raise FetchError("the service took too long to answer")
    except FetchError:
        raise
    except (urllib.error.URLError, OSError, ValueError, ssl.SSLError):
        raise FetchError("could not reach the service") from None
    if len(body) > max_bytes:
        raise FetchError("the service answered with too much data")
    return bytes(body).decode("utf-8", errors="replace")
