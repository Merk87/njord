from datetime import date

from fastapi import APIRouter, Depends, Query, UploadFile
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from njord.api.deps import AuthContext, auth, csrf_protected, get_db
from njord.documents.pdf_text import read_pages
from njord.imports.mortgage_pdf import parse_mortgage
from njord.imports.snapshot_csv import ImportFormatError
from njord.money import format_ppm, parse_amount, parse_percent_ppm
from njord.mortgage import pdf_import, service
from njord.mortgage.engine import Projection, months_between
from njord.mortgage.service import MortgageView
from njord.security.audit import record_audit

router = APIRouter(prefix="/mortgages", tags=["mortgages"])
MAX_PDF_BYTES = 2_000_000


def _read_pdf(file: UploadFile) -> bytes:
    data = file.file.read(MAX_PDF_BYTES + 1)
    if len(data) > MAX_PDF_BYTES:
        raise ImportFormatError("file is too large")
    return data


class ConfigIn(BaseModel):
    payment_day: int
    basis: str = Field(default="daily", max_length=12)


class TermIn(BaseModel):
    effective_from: date
    rate: str = Field(max_length=12)
    payment: str = Field(max_length=40)


class OverpaymentIn(BaseModel):
    on: date
    amount: str = Field(max_length=40)
    note: str = Field(default="", max_length=200)


def _schedule(p: Projection) -> list[dict]:
    return [
        {
            "start": r.start,
            "end": r.end,
            "opening_minor": r.opening,
            "interest_minor": r.interest,
            "payment_minor": r.payment,
            "overpayment_minor": r.overpayment,
            "principal_minor": r.principal,
            "closing_minor": r.closing,
        }
        for r in p.rows
    ]


def _view(v: MortgageView, today: date | None = None) -> dict:
    currency = v.account.currency
    summary = None
    schedule: list[dict] = []
    if v.projection is not None:
        p = v.projection
        schedule = _schedule(p)
        summary = {
            "repaid_on": p.repaid_on,
            "never_repaid": p.never_repaid,
            "total_interest_minor": p.total_interest,
            "months_left": v.months_left,
            "current_rate": format_ppm(v.current_term.annual_rate_ppm) if v.current_term else None,
            "current_payment_minor": v.current_term.payment_minor if v.current_term else None,
            "warnings": p.warnings,
        }
    return {
        "account_id": v.account.id,
        "name": v.account.name,
        "currency": currency,
        "configured": v.config is not None,
        "payment_day": v.config.payment_day if v.config else None,
        "basis": v.config.basis if v.config else None,
        "anchor": (
            {"as_of": v.anchor[0], "balance_minor": v.anchor[1]} if v.anchor is not None else None
        ),
        "terms": [
            {
                "id": t.id,
                "effective_from": t.effective_from,
                "rate": format_ppm(t.annual_rate_ppm),
                "payment_minor": t.payment_minor,
            }
            for t in v.terms
        ],
        "overpayments": [
            {"id": o.id, "on": o.on_date, "amount_minor": o.amount_minor, "note": o.note}
            for o in v.overpayments
        ],
        "overpaid_this_year_minor": service.overpaid_in_year(v, (today or date.today()).year),
        "summary": summary,
        "schedule": schedule,
        "drift": [
            {
                "from_date": d.from_date,
                "to_date": d.to_date,
                "expected_minor": d.expected,
                "actual_minor": d.actual,
                "difference_minor": d.difference,
            }
            for d in v.drift
        ],
    }


@router.get("")
def list_mortgages(_: AuthContext = Depends(auth), db: Session = Depends(get_db)):
    today = date.today()
    out = []
    for account in service.mortgage_accounts(db):
        view = _view(service.build_view(db, account.id, today))
        view.pop("schedule")  # the list stays small; the detail endpoint carries the schedule
        out.append(view)
    return out


@router.get("/{account_id}")
def get_mortgage(
    account_id: int,
    extra_monthly: str | None = Query(default=None, min_length=1, max_length=40),
    _: AuthContext = Depends(auth),
    db: Session = Depends(get_db),
):
    """The mortgage and its projection. With `extra_monthly` ("200.00"), also `what_if`: the
    same projection with that much overpaid on every payment date."""
    today = date.today()
    view = service.build_view(db, account_id, today)
    out = _view(view, today)
    if extra_monthly is not None:
        extra = parse_amount(extra_monthly, view.account.currency)
        p = service.what_if(view, extra)
        out["what_if"] = (
            None
            if p is None
            else {
                "extra_monthly_minor": extra,
                "repaid_on": p.repaid_on,
                "never_repaid": p.never_repaid,
                "months_left": (
                    max(months_between(today, p.repaid_on), 0) if p.repaid_on else None
                ),
                "total_interest_minor": p.total_interest,
                "interest_saved_minor": view.projection.total_interest - p.total_interest,
                "schedule": _schedule(p),
            }
        )
    return out


@router.put("/{account_id}")
def configure(
    account_id: int,
    body: ConfigIn,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    service.configure(db, account_id, body.payment_day, body.basis)
    record_audit(db, ctx.user.id, "mortgage.configure", f"account:{account_id}")
    db.commit()
    return _view(service.build_view(db, account_id, date.today()))


@router.post("/{account_id}/terms", status_code=201)
def add_term(
    account_id: int,
    body: TermIn,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    account = service.build_view(db, account_id, date.today()).account
    term = service.add_term(
        db,
        account_id,
        body.effective_from,
        parse_percent_ppm(body.rate),
        parse_amount(body.payment, account.currency),
    )
    record_audit(db, ctx.user.id, "mortgage.term.add", f"account:{account_id}")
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
    record_audit(db, ctx.user.id, "mortgage.term.delete", f"account:{account_id}")
    db.commit()


@router.post("/{account_id}/overpayments", status_code=201)
def add_overpayment(
    account_id: int,
    body: OverpaymentIn,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    account = service.build_view(db, account_id, date.today()).account
    row = service.add_overpayment(
        db, account_id, body.on, parse_amount(body.amount, account.currency), body.note
    )
    record_audit(db, ctx.user.id, "mortgage.overpayment.add", f"account:{account_id}")
    db.commit()
    return {"id": row.id}


@router.delete("/{account_id}/overpayments/{overpayment_id}", status_code=204)
def delete_overpayment(
    account_id: int,
    overpayment_id: int,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    service.delete_overpayment(db, account_id, overpayment_id)
    record_audit(db, ctx.user.id, "mortgage.overpayment.delete", f"account:{account_id}")
    db.commit()


def _plan_json(plan: pdf_import.Plan) -> dict:
    doc = plan.doc
    return jsonable_encoder(
        {
            "lender": doc.lender,
            "as_of": doc.as_of,
            "balance_minor": doc.balance_minor,
            "payment_minor": doc.payment_minor,
            "rate": format_ppm(doc.rate_ppm),
            "configure": (
                {"payment_day": plan.configure[0], "basis": plan.configure[1]}
                if plan.configure
                else None
            ),
            "new_snapshots": [{"as_of": d, "amount_minor": a} for d, a in plan.new_snapshots],
            "matching_snapshots": plan.matching_snapshots,
            "terms": [
                {
                    "effective_from": t.effective_from,
                    "rate": format_ppm(t.rate_ppm),
                    "payment_minor": t.payment_minor,
                    "status": t.status,
                }
                for t in plan.terms
            ],
            "conflicts": plan.conflicts,
            "can_commit": plan.can_commit,
        }
    )


@router.post("/{account_id}/import/preview")
def preview_pdf(
    account_id: int,
    file: UploadFile,
    _: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    doc = parse_mortgage(read_pages(_read_pdf(file)))
    return _plan_json(pdf_import.plan_import(db, account_id, doc))


@router.post("/{account_id}/import/commit")
def commit_pdf(
    account_id: int,
    file: UploadFile,
    ctx: AuthContext = Depends(csrf_protected),
    db: Session = Depends(get_db),
):
    doc = parse_mortgage(read_pages(_read_pdf(file)))
    plan = pdf_import.plan_import(db, account_id, doc)
    pdf_import.apply_import(db, account_id, plan)
    record_audit(db, ctx.user.id, "mortgage.import", f"account:{account_id}")
    db.commit()
    return _view(service.build_view(db, account_id, date.today()))
