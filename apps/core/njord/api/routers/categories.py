from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from njord.api.deps import AuthContext, auth, csrf_protected, get_db
from njord.categories import service
from njord.security.audit import record_audit

router = APIRouter(prefix="/categories", tags=["categories"])


class RuleIn(BaseModel):
    payee: str = Field(min_length=1, max_length=200)
    category: str = Field(max_length=200)


class BulkIn(BaseModel):
    rules: list[RuleIn] = Field(max_length=100)


@router.get("/suggestions")
def get_suggestions(
    end: date | None = None, _: AuthContext = Depends(auth), db: Session = Depends(get_db)
):
    return {
        "categories": service.categories_in_use(db),
        "payees": service.uncategorised_payees(db, end or date.today()),
    }


@router.get("/rules")
def get_rules(_: AuthContext = Depends(auth), db: Session = Depends(get_db)):
    return {"rules": service.list_rules(db)}


@router.put("/rules")
def put_rule(
    body: RuleIn, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    updated = service.set_rule(db, body.payee, body.category)
    record_audit(db, ctx.user.id, "category.rule", "rules:1", {"updated": updated})
    db.commit()
    return {"updated": updated}


@router.put("/rules/bulk")
def put_rules(
    body: BulkIn, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    updated = sum(service.set_rule(db, r.payee, r.category) for r in body.rules)
    record_audit(db, ctx.user.id, "category.rule", f"rules:{len(body.rules)}", {"updated": updated})
    db.commit()
    return {"updated": updated}
