"""An account's imports, and undoing one."""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session

from njord.api.deps import AuthContext, auth, csrf_protected, get_db
from njord.imports.undo import AlreadyUndone, list_imports, undo_import
from njord.models import Account

router = APIRouter(tags=["imports"])


@router.get("/accounts/{account_id}/imports")
def account_imports(account_id: int, _: AuthContext = Depends(auth), db: Session = Depends(get_db)):
    if db.get(Account, account_id) is None:
        raise HTTPException(status_code=404, detail="No such account")
    return jsonable_encoder(list_imports(db, account_id))


@router.delete("/imports/{batch_id}")
def undo(batch_id: int, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)):
    try:
        transactions, balances = undo_import(db, batch_id, ctx.user.id)
    except LookupError:
        raise HTTPException(status_code=404, detail="No such import") from None
    except AlreadyUndone:
        raise HTTPException(status_code=409, detail="This import was already undone") from None
    db.commit()
    return {"transactions": transactions, "balances": balances}
