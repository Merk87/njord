"""Reading an uploaded file with a size limit, before any parser sees it."""

from fastapi import UploadFile

from njord.imports.snapshot_csv import ImportFormatError


def read_upload(file: UploadFile, max_bytes: int) -> bytes:
    """The file's bytes; larger than `max_bytes` is refused without reading the rest."""
    data = file.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ImportFormatError("file is too large")
    return data
