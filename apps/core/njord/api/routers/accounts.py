from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from njord.accounts import service
from njord.accounts.types import ACCOUNT_TYPES, effective_liquid
from njord.api.deps import AuthContext, auth, csrf_protected, get_db
from njord.api.schemas import (
    AccountCloseIn,
    AccountIn,
    AccountOut,
    InstitutionIn,
    InstitutionOut,
    OwnerShareOut,
    OwnersIn,
)
from njord.models import Account, AccountOwner, HouseholdMember, Institution
from njord.security.audit import record_audit

router = APIRouter(tags=["accounts"])


def _owner_map(owners: list) -> dict[int, int]:
    ids = [o.member_id for o in owners]
    if len(set(ids)) != len(ids):
        raise service.OwnershipError("each owner may be listed only once")
    return {o.member_id: o.share_bp for o in owners}


def _out(db: Session, account: Account) -> AccountOut:
    inst = db.get(Institution, account.institution_id)
    rows = db.execute(
        select(AccountOwner.member_id, HouseholdMember.name, AccountOwner.share_bp)
        .join(HouseholdMember, HouseholdMember.id == AccountOwner.member_id)
        .where(AccountOwner.account_id == account.id)
        .order_by(AccountOwner.member_id)
    ).all()
    return AccountOut(
        id=account.id,
        institution_id=account.institution_id,
        institution=inst.name,
        name=account.name,
        type=account.type,
        kind=ACCOUNT_TYPES[account.type].kind,
        currency=account.currency,
        status=account.status,
        liquid=effective_liquid(account),
        closed_on=account.closed_on,
        owners=[OwnerShareOut(member_id=m, member_name=n, share_bp=sh) for m, n, sh in rows],
    )


@router.get("/institutions", response_model=list[InstitutionOut])
def list_institutions(_: AuthContext = Depends(auth), db: Session = Depends(get_db)):
    return [
        InstitutionOut(id=i.id, name=i.name)
        for i in db.scalars(select(Institution).order_by(Institution.name))
    ]


@router.post("/institutions", response_model=InstitutionOut, status_code=201)
def create_institution(
    body: InstitutionIn, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    existing = db.scalar(select(Institution).where(Institution.name == body.name.strip()))
    if existing is not None:
        raise HTTPException(status_code=409, detail="Institution already exists")
    inst = service.create_institution(db, body.name)
    record_audit(db, ctx.user.id, "institution.create", f"institution:{inst.id}")
    db.commit()
    return InstitutionOut(id=inst.id, name=inst.name)


@router.get("/accounts", response_model=list[AccountOut])
def list_accounts(_: AuthContext = Depends(auth), db: Session = Depends(get_db)):
    return [_out(db, a) for a in db.scalars(select(Account).order_by(Account.id))]


@router.post("/accounts", response_model=AccountOut, status_code=201)
def create_account(
    body: AccountIn, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    if db.get(Institution, body.institution_id) is None:
        raise HTTPException(status_code=422, detail="Unknown institution")
    duplicate = db.scalar(
        select(Account.id).where(
            Account.institution_id == body.institution_id,
            func.lower(Account.name) == body.name.strip().lower(),
        )
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=409, detail="An account with that name already exists at this institution"
        )
    account = service.create_account(
        db,
        institution_id=body.institution_id,
        name=body.name,
        type=body.type,
        currency=body.currency,
        owners=_owner_map(body.owners),
    )
    record_audit(db, ctx.user.id, "account.create", f"account:{account.id}", {"type": account.type})
    db.commit()
    return _out(db, account)


@router.put("/accounts/{account_id}/owners", response_model=AccountOut)
def set_owners(
    account_id: int,
    body: OwnersIn,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    service.set_owners(db, account_id, _owner_map(body.owners))
    record_audit(db, ctx.user.id, "account.owners", f"account:{account_id}")
    db.commit()
    return _out(db, db.get(Account, account_id))


class CurrencyIn(BaseModel):
    currency: str = Field(min_length=3, max_length=3)


@router.put("/accounts/{account_id}/currency", response_model=AccountOut)
def set_currency(
    account_id: int,
    body: CurrencyIn,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    try:
        account = service.set_currency(db, account_id, body.currency.upper())
    except service.AccountInUse as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    record_audit(db, ctx.user.id, "account.currency", f"account:{account_id}")
    db.commit()
    return _out(db, account)


@router.post("/accounts/{account_id}/close", response_model=AccountOut)
def close(
    account_id: int,
    body: AccountCloseIn,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    service.close_account(db, account_id, body.on)
    record_audit(db, ctx.user.id, "account.close", f"account:{account_id}")
    db.commit()
    return _out(db, db.get(Account, account_id))


@router.get("/accounts/{account_id}/usage")
def account_usage(account_id: int, _: AuthContext = Depends(auth), db: Session = Depends(get_db)):
    return service.usage(db, account_id)


@router.delete("/accounts/{account_id}", status_code=204)
def delete(
    account_id: int, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    service.delete_account(db, account_id)
    record_audit(db, ctx.user.id, "account.delete", f"account:{account_id}")
    db.commit()
