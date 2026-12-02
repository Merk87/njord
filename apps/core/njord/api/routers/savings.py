from datetime import date

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from njord.api.deps import AuthContext, auth, csrf_protected, get_db
from njord.money import parse_percent_ppm
from njord.savings import service
from njord.savings.service import MATURITY_WARNING_DAYS, SavingsView
from njord.security.audit import record_audit

router = APIRouter(prefix="/savings", tags=["savings"])


class TermIn(BaseModel):
    effective_from: date
    rate: str = Field(max_length=12)
    fixed_until: date | None = None


def _view(v: SavingsView) -> dict:
    current = None
    maturing = False
    if v.current is not None:
        left = (v.current.fixed_until - v.accrued_to).days if v.current.fixed_until else None
        maturing = left is not None and 0 <= left <= MATURITY_WARNING_DAYS
        current = {
            "effective_from": v.current.effective_from,
            "rate": service.rate_text(v.current.aer_ppm),
            "fixed_until": v.current.fixed_until,
            "days_left": left,
        }
    balance = None
    if v.balance is not None:
        balance = {"as_of": v.balance.as_of, "amount_minor": v.balance.amount_minor}
    return {
        "account_id": v.account.id,
        "name": v.account.name,
        "type": v.account.type,
        "currency": v.account.currency,
        "terms": [
            {
                "id": t.id,
                "effective_from": t.effective_from,
                "rate": service.rate_text(t.aer_ppm),
                "fixed_until": t.fixed_until,
            }
            for t in v.terms
        ],
        "current": current,
        "maturing_soon": maturing,
        "balance": balance,
        "accrued_minor": v.accrued_minor,
        "estimated_minor": (balance["amount_minor"] + v.accrued_minor) if balance else None,
        "is_estimate": bool(v.terms and balance),
    }


@router.get("")
def list_savings(_: AuthContext = Depends(auth), db: Session = Depends(get_db)):
    today = date.today()
    return [_view(service.build_view(db, a, today)) for a in service.savings_accounts(db)]


@router.post("/{account_id}/terms", status_code=201)
def add_term(
    account_id: int,
    body: TermIn,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    term = service.add_term(
        db, account_id, body.effective_from, parse_percent_ppm(body.rate), body.fixed_until
    )
    record_audit(db, ctx.user.id, "savings.term.add", f"account:{account_id}")
    db.commit()
    return {"id": term.id}


@router.delete("/{account_id}/terms/{term_id}", status_code=204)
def delete_term(
    account_id: int,
    term_id: int,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    service.delete_term(db, account_id, term_id)
    record_audit(db, ctx.user.id, "savings.term.delete", f"account:{account_id}")
    db.commit()
    return Response(status_code=204)
