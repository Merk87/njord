"""Routes for the desktop app's own window only (`host_only`): the setup code, so the first run
needs no terminal; a new password for someone who lost theirs while nobody else can sign in; and
sharing on the home network, with "Add a device".

They need no session by design: the token the app hands to its window, and the request coming from
this computer, are the proof. Elsewhere (Docker, scripts/serve.sh) they answer 404.
"""

import asyncio
import io
from dataclasses import asdict, replace
from datetime import UTC, datetime

import segno
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.accounts.people import reset_password_on_this_computer
from njord.api.deps import get_db, host_only
from njord.models import HouseholdMember, User
from njord.security.audit import record_audit
from njord.security.ratelimit import RateLimited
from njord.sharing.certs import load_or_make_authority, reset_authority, spki_pin
from njord.sharing.listeners import PAIRING_PORT, Listeners
from njord.sharing.pairing import CODE_MINUTES, SUPPORTED_PLATFORMS, make_pairing_app
from njord.sharing.state import sharing_settings, turn_off, turn_on

router = APIRouter(prefix="/host", tags=["host"], dependencies=[Depends(host_only)])


class PasswordIn(BaseModel):
    password: str = Field(max_length=500)


@router.get("/setup-code")
def setup_code(request: Request):
    return {"code": request.app.state.setup_code}


@router.get("/sign-ins")
def sign_ins(db: Session = Depends(get_db)):
    rows = db.execute(
        select(User.id, User.username, HouseholdMember.name)
        .join(HouseholdMember, HouseholdMember.id == User.member_id)
        .order_by(HouseholdMember.id, User.id)
    )
    return [{"user_id": uid, "username": username, "name": name} for uid, username, name in rows]


@router.put("/sign-ins/{user_id}/password", status_code=204)
def new_password(user_id: int, body: PasswordIn, request: Request, db: Session = Depends(get_db)):
    try:
        request.app.state.host_limiter.check("host")
    except RateLimited:
        raise HTTPException(status_code=429, detail="Too many attempts, try again later") from None
    reset_password_on_this_computer(db, user_id, body.password)
    record_audit(db, None, "host.password.reset", f"user:{user_id}")
    db.commit()
    return Response(status_code=204)


class SharingIn(BaseModel):
    on: bool


def _listeners(request: Request) -> Listeners | None:
    return request.app.state.listeners


def _needs_listeners(request: Request) -> Listeners:
    listeners = _listeners(request)
    if listeners is None:
        raise HTTPException(status_code=409, detail="Sharing works only in the Njord app")
    return listeners


@router.get("/sharing")
async def sharing(request: Request, db: Session = Depends(get_db)):
    listeners = _listeners(request)
    if listeners is None:
        return {
            "state": "unavailable",
            "address": None,
            "url": None,
            "address_changed": False,
            "fingerprint": None,
        }
    status = await listeners.check(db)  # never fails: a problem shows as paused
    db.commit()
    return asdict(status)


@router.put("/sharing")
async def set_sharing(body: SharingIn, request: Request, db: Session = Depends(get_db)):
    listeners = _needs_listeners(request)
    if body.on:
        network = await asyncio.to_thread(listeners.network_now)
        if network is None:
            raise HTTPException(
                status_code=409,
                detail="Njord cannot see this computer's network. Check it is connected, and on "
                "a Mac that Njord may use the local network (System Settings › Privacy & "
                "Security › Local Network).",
            )
        turn_on(db, network)  # this network is home from now on
    else:
        turn_off(db)
        await listeners.close_pairing()
        request.app.state.pairing_window.close()
    record_audit(db, None, "sharing.on" if body.on else "sharing.off", "")
    db.commit()
    try:
        status = await listeners.apply(db)
    except OSError:
        raise HTTPException(
            status_code=409,
            detail=f"Port {listeners.port} is already used by another program on this computer: "
            "Njord cannot share until it is free.",
        ) from None
    return asdict(status)


@router.post("/pairing")
async def open_pairing(request: Request, db: Session = Depends(get_db)):
    listeners = _needs_listeners(request)
    status = await listeners.apply(db)
    if status.state != "on":
        raise HTTPException(status_code=409, detail="Turn on sharing first")
    if status.address_changed:  # showing the QR again is how devices learn the new address
        home = sharing_settings(db).home
        if home is not None:
            turn_on(db, replace(home, address=status.address))
        status = await listeners.apply(db)
    window = request.app.state.pairing_window
    code = window.open()
    ca = load_or_make_authority(listeners.folder, listeners.name, datetime.now(UTC))
    page = make_pairing_app(
        window,
        ca,
        open_url=status.url,
        platforms=SUPPORTED_PLATFORMS,
        limiter=request.app.state.pairing_limiter,
        mark=status.fingerprint or "",
    )
    try:
        await listeners.open_pairing(page, seconds=CODE_MINUTES * 60)
    except OSError:
        window.close()
        raise HTTPException(
            status_code=409,
            detail=f"Port {PAIRING_PORT} is already used by another program on this computer: "
            "close it and try again.",
        ) from None
    url = f"http://{status.address}:{PAIRING_PORT}/pair/{code}"
    pin = "sha256/" + spki_pin(ca.cert_pem)
    payload = f"{url}#pin={pin}"
    svg = io.BytesIO()
    # Dark on light whatever the theme: a QR code needs the contrast to scan.
    segno.make(payload, error="m").save(
        svg, kind="svg", scale=6, border=2, dark="#17171f", light="#ffffff", xmldecl=False
    )
    record_audit(db, None, "sharing.pairing", "")
    db.commit()
    return {
        "url": url,
        "qr_payload": payload,
        "qr_svg": svg.getvalue().decode(),
        "pin": pin,
        "fingerprint": status.fingerprint,
        "expires_at": window.expires_at.isoformat(),
    }


@router.delete("/pairing", status_code=204)
async def close_pairing(request: Request):
    listeners = _needs_listeners(request)
    await listeners.close_pairing()
    request.app.state.pairing_window.close()
    return Response(status_code=204)


@router.post("/sharing/reset", status_code=204)
async def reset_sharing(request: Request, db: Session = Depends(get_db)):
    """A new authority: every device has to trust Njord again."""
    listeners = _needs_listeners(request)
    turn_off(db)
    request.app.state.pairing_window.close()
    await listeners.apply(db)  # stops listening
    reset_authority(listeners.folder)
    record_audit(db, None, "sharing.reset", "")
    db.commit()
    return Response(status_code=204)
