from dataclasses import asdict

from fastapi import APIRouter, Depends, UploadFile
from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session

from njord.api.deps import AuthContext, csrf_protected, get_db
from njord.imports.snapshot_csv import MAX_BYTES, ImportFormatError, commit, preview

router = APIRouter(prefix="/imports/snapshots", tags=["imports"])


def _read(file: UploadFile) -> bytes:
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ImportFormatError("file is too large")
    return data


@router.post("/preview")
def preview_import(
    file: UploadFile, _: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    return jsonable_encoder(asdict(preview(db, _read(file))))


@router.post("/commit")
def commit_import(
    file: UploadFile, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    batch = commit(db, _read(file), ctx.user.id)
    db.commit()
    return {"batch_id": batch.id, "row_count": batch.row_count}
