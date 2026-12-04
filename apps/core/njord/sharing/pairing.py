"""Adding a device: a short-lived code, and the page it opens on the phone or computer.

The page runs over plain HTTP on the home network (the device does not trust Njord yet), only while
"Add a device" is open on the host. It serves the guidance for the device's platform and the home
authority's certificate: as a configuration profile for iPhone and iPad, as a `.crt` elsewhere.
Trust is not access: the device still signs in with its own sign-in afterwards.

The page and its stylesheet live in this module (not template files) so the installed package
always carries them. Its colours are copied from apps/dashboard/src/lib/palette.ts: keep in step.
"""

import base64
import hashlib
import html
import plistlib
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, Response
from starlette.routing import Route

from njord.security.ratelimit import LoginRateLimiter
from njord.setup import code_matches, new_setup_code
from njord.sharing.certs import Authority, spki_pin

CODE_MINUTES = 10
# Platforms that honour the authority's name constraints (spike B, 2026-12-04). Android's Chrome
# honoured neither the address nor the name constraint of a user-installed authority, so Android
# is not offered browser pairing: its users wait for the Njord app, which pins the certificate.
SUPPORTED_PLATFORMS = frozenset({"iphone", "mac", "windows"})
CSP = (
    "default-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)


class PairingWindow:
    """One code at a time, valid for ten minutes and for several devices while it is open."""

    def __init__(self, now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._now = now
        self._code: str | None = None
        self.expires_at: datetime | None = None

    def open(self) -> str:
        self._code = new_setup_code()
        self.expires_at = self._now() + timedelta(minutes=CODE_MINUTES)
        return self._code

    @property
    def code(self) -> str | None:
        return self._code

    def valid(self, code: str) -> bool:
        if self._code is None or self.expires_at is None or self._now() >= self.expires_at:
            return False
        return code_matches(self._code, code)

    def close(self) -> None:
        self._code = None
        self.expires_at = None


def platform_of(user_agent: str) -> str:
    ua = user_agent or ""
    if any(word in ua for word in ("iPhone", "iPad", "iPod")):
        return "iphone"
    if "Android" in ua:
        return "android"
    if "Windows" in ua:
        return "windows"
    if "Macintosh" in ua or "Mac OS X" in ua:
        return "mac"
    return "other"


def _der(cert_pem: bytes) -> bytes:
    return x509.load_pem_x509_certificate(cert_pem).public_bytes(serialization.Encoding.DER)


def mobileconfig(ca_pem: bytes, name: str) -> bytes:
    """An (unsigned) configuration profile holding the home authority, for iPhone and iPad."""
    pin = spki_pin(ca_pem)
    tag = base64.b32encode(hashlib.sha256(pin.encode()).digest()).decode()[:8].lower()
    stable = uuid.uuid5(uuid.NAMESPACE_URL, f"njord:{pin}")
    payload = {
        "PayloadType": "com.apple.security.root",
        "PayloadVersion": 1,
        "PayloadIdentifier": f"local.njord.{tag}.root",
        "PayloadUUID": str(uuid.uuid5(stable, "root")).upper(),
        "PayloadDisplayName": name,
        "PayloadContent": _der(ca_pem),
    }
    profile = {
        "PayloadType": "Configuration",
        "PayloadVersion": 1,
        "PayloadIdentifier": f"local.njord.{tag}",
        "PayloadUUID": str(stable).upper(),
        "PayloadDisplayName": name,
        "PayloadDescription": "Lets this device open Njord at home securely. It vouches only for "
        "addresses on your home network.",
        "PayloadContent": [payload],
    }
    return plistlib.dumps(profile)


STEPS = {
    "iphone": (
        "Tap <strong>Download the profile</strong>, then <strong>Allow</strong>.",
        "Open Settings › General › VPN &amp; Device Management, tap "
        "<strong>Njord at home</strong> and <strong>Install</strong>.",
        "Open Settings › General › About › Certificate Trust Settings and turn on "
        "<strong>Njord at home</strong>.",
        "Come back here and tap <strong>Open Njord</strong>.",
    ),
    "android": (
        "Tap <strong>Download the certificate</strong>.",
        "Open Settings › Security › Encryption &amp; credentials (on some phones: More security "
        "settings) › Install a certificate › <strong>CA certificate</strong>, tap "
        "<strong>Install anyway</strong> and choose the file you downloaded.",
        "Come back here and tap <strong>Open Njord</strong>.",
    ),
    "mac": (
        "Click <strong>Download the certificate</strong> and open the file.",
        "In Keychain Access, double-click <strong>Njord at home</strong>, open Trust and set "
        "“When using this certificate” to <strong>Always Trust</strong>. Your Mac asks for your "
        "password.",
        "Come back here and click <strong>Open Njord</strong>.",
    ),
    "windows": (
        "Click <strong>Download the certificate</strong> and open the file.",
        "Click <strong>Install Certificate</strong>, choose Current User, then “Place all "
        "certificates in the following store” › Browse › <strong>Trusted Root Certification "
        "Authorities</strong>, then Finish and Yes.",
        "Come back here and click <strong>Open Njord</strong>.",
    ),
}
NAMES = {"iphone": "iPhone or iPad", "android": "Android", "mac": "Mac", "windows": "Windows"}

STYLE = """:root{--page:#f4f4f7;--surface:#ffffff;--ink:#17171f;--muted:#5c5c6e;--line:#e2e2ea;
--accent:#5b3df5;--on-accent:#ffffff}
@media (prefers-color-scheme:dark){:root{--page:#0f0f14;--surface:#18181f;--ink:#f1f1f6;
--muted:#a6a6b8;--line:#2e2e3a;--accent:#8f7bff;--on-accent:#0f0f14}}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--ink);
font:17px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:34rem;margin:0 auto;padding:1.5rem 1.25rem 3rem}
h1{font-size:1.6rem;margin:.5rem 0 .25rem}p{margin:.5rem 0}.muted{color:var(--muted)}
.card{background:var(--surface);border-radius:24px;padding:1.25rem 1.5rem;margin:1rem 0}
ol{padding-left:1.25rem}li{margin:.5rem 0}
.button{display:inline-block;background:var(--accent);color:var(--on-accent);border-radius:999px;
padding:.7rem 1.2rem;font-weight:600;text-decoration:none;margin:.25rem .5rem .25rem 0}
.ghost{background:transparent;color:var(--ink);border:1px solid var(--line)}
code{font-size:1rem;letter-spacing:.05em}details{margin-top:1rem}summary{cursor:pointer}"""


def _steps(platform: str, code: str, open_url: str) -> str:
    download = (
        f'<a class="button" href="/pair/{code}/njord.mobileconfig">Download the profile</a>'
        if platform == "iphone"
        else f'<a class="button" href="/pair/{code}/njord.crt">Download the certificate</a>'
    )
    items = "".join(f"<li>{step}</li>" for step in STEPS[platform])
    return (
        f"<p>{download}</p><ol>{items}</ol>"
        f'<p><a class="button ghost" href="{html.escape(open_url)}">Open Njord</a></p>'
    )


def _page(platform: str, code: str, open_url: str, platforms: set[str], mark: str) -> str:
    if platform in platforms:
        body = _steps(platform, code, open_url)
    elif platform in NAMES:
        body = (
            f"<p>On {NAMES[platform]}, Njord will open through the Njord app, which is on its "
            "way. Until then, use another device or this computer's browser.</p>"
        )
    else:
        body = "<p>Choose your kind of device below.</p>"
    others = "".join(
        f"<details><summary>{NAMES[p]}</summary>{_steps(p, code, open_url)}</details>"
        for p in ("iphone", "android", "mac", "windows")
        if p != platform and p in platforms
    )
    return (
        '<!doctype html><html lang="en-GB"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>Add this device to Njord</title><link rel="stylesheet" href="/pair/style.css">'
        "<main><h1>Add this device to Njord</h1>"
        '<p class="muted">Once, on each device: it lets this device open Njord at home securely. '
        "Afterwards you sign in as usual.</p>"
        f'<div class="card">{body}</div>'
        f'<p class="muted">The code on your computer should read <code>{html.escape(mark)}</code>.'
        "</p>"
        f'<div class="card"><p><strong>Another kind of device?</strong></p>{others}</div>'
        "</main></html>"
    )


def _expired() -> HTMLResponse:
    page = (
        '<!doctype html><html lang="en-GB"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>Code expired</title><link rel="stylesheet" href="/pair/style.css">'
        "<main><h1>This code has expired</h1><p>On the computer that runs Njord, open Add a "
        "device again and scan the new code.</p></main></html>"
    )
    return HTMLResponse(page, status_code=404, headers={"Content-Security-Policy": CSP})


def make_pairing_app(
    window: PairingWindow,
    ca: Authority,
    open_url: str,
    platforms: set[str] | frozenset[str] = SUPPORTED_PLATFORMS,
    limiter: LoginRateLimiter | None = None,
    mark: str = "",
) -> Starlette:
    limiter = limiter or LoginRateLimiter(max_attempts=5, window_seconds=300)
    headers = {
        "Content-Security-Policy": CSP,
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
    }

    def gate(request: Request) -> Response | None:
        client = request.client.host if request.client else "?"
        if limiter.blocked(client):
            return Response("Too many attempts, try again later", status_code=429)
        if window.valid(request.path_params["code"]):
            return None
        limiter.check(client)  # counts the wrong guess; the next over the limit is refused above
        return _expired()

    async def style(_request: Request) -> Response:
        return Response(STYLE, media_type="text/css", headers=headers)

    async def page(request: Request) -> Response:
        if (refused := gate(request)) is not None:
            return refused
        platform = platform_of(request.headers.get("user-agent", ""))
        code = window.code or ""  # the stored code, never the text of the request
        body = _page(platform, code, open_url, set(platforms), mark)
        return HTMLResponse(body, headers=headers)

    async def profile(request: Request) -> Response:
        if (refused := gate(request)) is not None:
            return refused
        return Response(
            mobileconfig(ca.cert_pem, "Njord at home"),
            media_type="application/x-apple-aspen-config",
            headers={**headers, "Content-Disposition": 'attachment; filename="njord.mobileconfig"'},
        )

    async def certificate(request: Request) -> Response:
        if (refused := gate(request)) is not None:
            return refused
        return Response(
            _der(ca.cert_pem),
            media_type="application/x-x509-ca-cert",
            headers={**headers, "Content-Disposition": 'attachment; filename="njord.crt"'},
        )

    return Starlette(
        routes=[
            Route("/pair/style.css", style),
            Route("/pair/{code}", page),
            Route("/pair/{code}/njord.mobileconfig", profile),
            Route("/pair/{code}/njord.crt", certificate),
        ]
    )
