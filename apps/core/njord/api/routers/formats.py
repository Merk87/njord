"""Stored import formats: how a bank's CSV is read, confirmed once by a person."""

import json
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Response, UploadFile
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.api.deps import AuthContext, auth, csrf_protected, get_db
from njord.api.uploads import read_upload
from njord.imports.any_csv import read_any_csv
from njord.imports.formats import (
    FormatExists,
    build_preview,
    delete_format,
    format_usage,
    mapping_from_json,
    save_format,
)
from njord.imports.snapshot_csv import ImportFormatError
from njord.imports.transactions import MAX_BYTES
from njord.models import ImportFormat

router = APIRouter(prefix="/imports/formats", tags=["imports"])


def _out(made: ImportFormat) -> dict:
    return {
        "id": made.id,
        "bank": made.bank,
        "header": json.loads(made.header),
        "mapping": json.loads(made.mapping),
        "created_at": made.created_at,
    }


@router.post("/preview")
def preview_format(
    file: UploadFile,
    mapping: Annotated[str | None, Form()] = None,
    bank: Annotated[str | None, Form()] = None,
    _: AuthContext = Depends(csrf_protected),
):
    csv = read_any_csv(read_upload(file, MAX_BYTES))
    chosen = mapping_from_json(mapping, csv.header) if mapping and mapping.strip() else None
    return build_preview(csv, chosen)


@router.post("", status_code=201)
def create_format(
    file: UploadFile,
    mapping: Annotated[str, Form()] = "",
    bank: Annotated[str, Form()] = "",
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    csv = read_any_csv(read_upload(file, MAX_BYTES))
    if not mapping.strip():
        raise ImportFormatError("the columns are missing: say which column is which")
    chosen = mapping_from_json(mapping, csv.header)
    try:
        made = save_format(db, bank, csv, chosen, ctx.user.id)
    except FormatExists as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    db.commit()
    return jsonable_encoder(_out(made))


@router.get("")
def list_formats(_: AuthContext = Depends(auth), db: Session = Depends(get_db)):
    found = list(db.scalars(select(ImportFormat).order_by(ImportFormat.id)))
    usage = format_usage(db, [f.id for f in found])
    return jsonable_encoder(
        [
            {
                "id": f.id,
                "bank": f.bank,
                "header": json.loads(f.header),
                "created_at": f.created_at,
                "used": usage[f.id],
            }
            for f in found
        ]
    )


@router.delete("/{format_id}", status_code=204)
def remove_format(
    format_id: int, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    if not delete_format(db, format_id, ctx.user.id):
        raise HTTPException(status_code=404, detail="No such format")
    db.commit()
    return Response(status_code=204)
