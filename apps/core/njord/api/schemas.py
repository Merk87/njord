from datetime import date

from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=500)


class UserOut(BaseModel):
    id: int
    username: str
    member_id: int
    member_name: str


class SessionOut(BaseModel):
    user: UserOut
    csrf_token: str


class MemberOut(BaseModel):
    id: int
    name: str


class InstitutionIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class InstitutionOut(BaseModel):
    id: int
    name: str


class OwnerShareIn(BaseModel):
    member_id: int
    share_bp: int


class OwnerShareOut(OwnerShareIn):
    member_name: str


class AccountIn(BaseModel):
    institution_id: int
    name: str = Field(min_length=1, max_length=120)
    type: str = Field(max_length=30)
    currency: str = Field(min_length=3, max_length=3)
    owners: list[OwnerShareIn] = Field(min_length=1)


class OwnersIn(BaseModel):
    owners: list[OwnerShareIn] = Field(min_length=1)


class AccountCloseIn(BaseModel):
    on: date


class AccountOut(BaseModel):
    id: int
    institution_id: int
    institution: str
    name: str
    type: str
    kind: str
    currency: str
    status: str
    liquid: bool
    closed_on: date | None
    owners: list[OwnerShareOut]


class SnapshotIn(BaseModel):
    account_id: int
    as_of: date
    amount: str = Field(max_length=40)


class SnapshotOut(BaseModel):
    id: int
    account_id: int
    as_of: date
    amount_minor: int
    currency: str
    source: str


class FxIn(BaseModel):
    as_of: date
    base: str = Field(min_length=3, max_length=3)
    quote: str = Field(min_length=3, max_length=3)
    rate: str = Field(max_length=30)


class FxOut(BaseModel):
    id: int
    as_of: date
    base: str
    quote: str
    rate: str
    source: str


class MetaOut(BaseModel):
    is_demo: bool
    reporting_currency: str
    version: str
