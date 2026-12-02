def security_headers(path: str, secure: bool = False) -> dict[str, str]:
    """Headers for every response. `secure` adds HSTS and is true only when served over HTTPS."""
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
    if secure:
        headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if path.startswith("/api"):
        headers["Cache-Control"] = "no-store"
    return headers
