from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from njord.api.deps import AuthContext, auth, get_db
from njord.exportbackup import export_csv_snapshots, export_json
from njord.security.audit import record_audit

router = APIRouter(prefix="/export", tags=["export"])


@router.get("/json")
def download_json(ctx: AuthContext = Depends(auth), db: Session = Depends(get_db)):
    payload = export_json(db)
    record_audit(db, ctx.user.id, "export.json", "")
    db.commit()
    return JSONResponse(
        payload, headers={"Content-Disposition": 'attachment; filename="njord-export.json"'}
    )


@router.get("/csv")
def download_csv(ctx: AuthContext = Depends(auth), db: Session = Depends(get_db)):
    body = export_csv_snapshots(db)
    record_audit(db, ctx.user.id, "export.csv", "")
    db.commit()
    return Response(
        body,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="njord-snapshots.csv"'},
    )
