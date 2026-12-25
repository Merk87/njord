from dataclasses import asdict

from fastapi import APIRouter, Depends, UploadFile
from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session

from njord.api.deps import AuthContext, csrf_protected, get_db
from njord.api.uploads import read_upload
from njord.imports.snapshot_csv import MAX_BYTES, commit, preview

router = APIRouter(prefix="/imports/snapshots", tags=["imports"])


@router.post("/preview")
def preview_import(
    file: UploadFile, _: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    return jsonable_encoder(asdict(preview(db, read_upload(file, MAX_BYTES))))


@router.post("/commit")
def commit_import(
    file: UploadFile, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    batch = commit(db, read_upload(file, MAX_BYTES), ctx.user.id, file.filename)
    db.commit()
    return {"batch_id": batch.id, "row_count": batch.row_count}
