from fastapi import APIRouter, Depends, Form, UploadFile
from sqlalchemy.orm import Session

from njord.api.deps import AuthContext, csrf_protected, get_db
from njord.api.routers.accounts import _out
from njord.api.schemas import AccountOut
from njord.imports import inbox
from njord.imports import transactions as tx_import
from njord.imports.snapshot_csv import ImportFormatError

router = APIRouter(prefix="/inbox", tags=["inbox"])


def _read(files: list[UploadFile]) -> list[tuple[str, bytes]]:
    if len(files) > inbox.MAX_FILES:
        raise ImportFormatError(f"too many files (maximum {inbox.MAX_FILES})")
    out = []
    total = 0
    for f in files:
        data = f.file.read(tx_import.MAX_BYTES + 1)
        if len(data) > tx_import.MAX_BYTES:
            raise ImportFormatError(f"{f.filename or 'a file'} is too large")
        total += len(data)
        if total > inbox.MAX_TOTAL_BYTES:
            raise ImportFormatError("the files together are too large")
        out.append(((f.filename or "file")[:120], data))
    return out


@router.post("/preview")
def preview(
    files: list[UploadFile],
    assignments: str = Form(default="{}"),
    formats: str = Form(default="{}"),
    _: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    return inbox.process(
        db,
        _read(files),
        inbox.parse_assignments(assignments),
        False,
        None,
        inbox.parse_formats(formats),
    )


@router.post("/commit")
def commit(
    files: list[UploadFile],
    assignments: str = Form(default="{}"),
    formats: str = Form(default="{}"),
    skip: str = Form(default="[]"),
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    result = inbox.process(
        db,
        _read(files),
        inbox.parse_assignments(assignments),
        True,
        ctx.user.id,
        inbox.parse_formats(formats),
        inbox.parse_skip(skip),
    )
    db.commit()
    return result


@router.post("/accounts", response_model=AccountOut, status_code=201)
def create_account(
    body: inbox.ProposalIn,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    account = inbox.create_from_proposal(db, body, ctx.user.id)
    db.commit()
    return _out(db, account)
