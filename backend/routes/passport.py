from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..engines import data_registry as registry
from ..engines import passport_engine
from ..models.database_models import Business, Passport
from ..models.schemas import PassportRequest

router = APIRouter(prefix="/api", tags=["passport"])


def _get_passport(db: Session, passport_id: str) -> Passport:
    row = db.scalar(select(Passport).where(Passport.passport_id == passport_id))
    if row is None:
        raise HTTPException(status_code=404, detail=f"Passport '{passport_id}' not found.")
    return row


@router.get("/passport/reference-cases")
def reference_cases():
    return {
        "cases": list(registry.load_before_after()),
        "note": "Published equipment-level before/after record. No paired production history; "
        "the comparison is not causal and is not used for model training.",
    }


@router.post("/passport/generate", status_code=201)
def generate_passport(payload: PassportRequest, db: Session = Depends(get_db)):
    business_name = payload.business_name
    if payload.business_id is not None:
        business = db.get(Business, payload.business_id)
        if business is None:
            raise HTTPException(status_code=404, detail=f"Business {payload.business_id} not found.")
        business_name = business_name or business.name

    if payload.implementation_id is not None:
        if payload.business_id is None: raise HTTPException(422,'Business is required for implementation evidence.')
        from .journey import prefill
        linked=prefill(payload.business_id,payload.implementation_id,payload.baseline_period,payload.current_period,db)
        payload=PassportRequest(**linked)
    record = passport_engine.generate(payload, business_name=business_name)
    from ..models.database_models import Document, ExampleWorkspace
    record['data_mode']='EXAMPLE / SIMULATED' if payload.business_id and db.scalar(select(ExampleWorkspace.id).where(ExampleWorkspace.business_id==payload.business_id)) else 'Business user-provided evidence'
    record['implementation_id']=payload.implementation_id
    record['document_hashes']=[{'document_id':d.id,'sha256':d.sha256} for d in db.scalars(select(Document).where(Document.business_id==payload.business_id)) if f'document:{d.id}' in payload.document_references]
    row = Passport(
        passport_id=record["passport_id"],
        business_id=payload.business_id,
        payload=record,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return record


@router.get("/passport/{passport_id}")
def get_passport(passport_id: str, db: Session = Depends(get_db)):
    return _get_passport(db, passport_id).payload


@router.get("/passport/{passport_id}/pdf")
def passport_pdf(passport_id: str, db: Session = Depends(get_db)):
    row = _get_passport(db, passport_id)
    try:
        pdf = passport_engine.build_pdf(row.payload)
    except Exception as exc:
        raise HTTPException(status_code=500, detail="PDF generation failed. Review the saved passport and try again.") from exc
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{passport_id}.pdf"'},
    )


@router.get("/reports/{passport_id}")
def report(passport_id: str, db: Session = Depends(get_db)):
    return passport_pdf(passport_id, db)
