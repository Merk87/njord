"""The household's people and their sign-ins. Everyone signed in is equal (no administrator)."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from njord.accounts import people
from njord.api.deps import AuthContext, auth, csrf_protected, get_db
from njord.api.schemas import MemberOut, UserOut
from njord.models import HouseholdMember, User
from njord.security.audit import record_audit

router = APIRouter(tags=["people"])


class PersonIn(BaseModel):
    name: str = Field(max_length=200)


class NewPasswordIn(BaseModel):
    new: str = Field(max_length=500)


class SignInIn(BaseModel):
    member_id: int
    username: str = Field(max_length=100)
    password: str = Field(max_length=500)


@router.get("/members", response_model=list[MemberOut])
def members(_: AuthContext = Depends(auth), db: Session = Depends(get_db)):
    return [
        MemberOut(id=m.id, name=m.name)
        for m in db.scalars(select(HouseholdMember).order_by(HouseholdMember.id))
    ]


@router.get("/people")
def household_people(_: AuthContext = Depends(auth), db: Session = Depends(get_db)):
    """Settings > Household and people: each person, their sign-in and what they own."""
    return people.list_people(db)


@router.post("/members", response_model=MemberOut, status_code=201)
def add_person(
    body: PersonIn, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    member = people.add_person(db, body.name)
    record_audit(db, ctx.user.id, "person.add", f"member:{member.id}")
    db.commit()
    return MemberOut(id=member.id, name=member.name)


@router.put("/members/{member_id}", response_model=MemberOut)
def rename_person(
    member_id: int,
    body: PersonIn,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    member = people.rename_person(db, member_id, body.name)
    record_audit(db, ctx.user.id, "person.rename", f"member:{member_id}")
    db.commit()
    return MemberOut(id=member.id, name=member.name)


@router.delete("/members/{member_id}", status_code=204)
def remove_person(
    member_id: int, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    try:
        people.remove_person(db, member_id)
    except people.PersonInUse as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    record_audit(db, ctx.user.id, "person.remove", f"member:{member_id}")
    db.commit()


@router.get("/users", response_model=list[UserOut])
def sign_ins(_: AuthContext = Depends(auth), db: Session = Depends(get_db)):
    rows = db.execute(
        select(User, HouseholdMember)
        .join(HouseholdMember, HouseholdMember.id == User.member_id)
        .order_by(User.id)
    )
    return [
        UserOut(id=u.id, username=u.username, member_id=m.id, member_name=m.name) for u, m in rows
    ]


@router.post("/users", response_model=UserOut, status_code=201)
def add_sign_in(
    body: SignInIn, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    user = people.add_sign_in(db, body.member_id, body.username, body.password)
    record_audit(db, ctx.user.id, "sign_in.add", f"user:{user.id}")
    db.commit()
    member = db.get(HouseholdMember, user.member_id)
    return UserOut(id=user.id, username=user.username, member_id=member.id, member_name=member.name)


@router.delete("/users/{user_id}", status_code=204)
def remove_sign_in(
    user_id: int, ctx: AuthContext = Depends(csrf_protected), db: Session = Depends(get_db)
):
    people.remove_sign_in(db, user_id, ctx.user.id)
    record_audit(db, ctx.user.id, "sign_in.remove", f"user:{user_id}")
    db.commit()


@router.put("/users/{user_id}/password", status_code=204)
def set_password(
    user_id: int,
    body: NewPasswordIn,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    people.set_password(db, user_id, body.new, ctx.user.id)
    record_audit(db, ctx.user.id, "sign_in.password_set", f"user:{user_id}")
    db.commit()
