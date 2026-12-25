# Browsers remember HSTS for `localhost` too: sending it there would force the plain local server
# (http://localhost:8090) onto HTTPS for a year. IP addresses are never remembered, but are cheap
# to leave out as well.
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "[::1]"})


def security_headers(path: str, secure: bool = False, host: str = "") -> dict[str, str]:
    """Headers for every response. `secure` adds HSTS and is true only when served over HTTPS;
    `host` (the Host header) leaves it out for this computer's own names."""
    headers = {
        # The dashboard is a same-origin bundle: no inline script, no remote origins. Inline styles
        # are allowed because the charting library sets them on SVG elements at run time.
        "Content-Security-Policy": (
            "default-src 'self'; script-src 'self'; img-src 'self' data:; "
            "style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; "
            "base-uri 'self'; form-action 'self'"
        ),
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
        "Permissions-Policy": (
            "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()"
        ),
        "Cross-Origin-Opener-Policy": "same-origin",
        "Cross-Origin-Resource-Policy": "same-origin",
    }
    # The name without a port: "localhost:443" and "[::1]:443" count as local too.
    name = host.split("]")[0] + "]" if host.startswith("[") else host.split(":")[0]
    if secure and name.lower() not in LOCAL_HOSTS:
        headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if path.startswith("/api"):
        headers["Cache-Control"] = "no-store"
    return headers
