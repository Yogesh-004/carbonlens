from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..engines.validation_engine import validate_period
from ..models.database_models import Business, Production
from ..models.schemas import ProductionCreate, ProductionRead

router = APIRouter(prefix="/api/production", tags=["production"])


@router.post("", response_model=ProductionRead, status_code=201)
def upsert_production(payload: ProductionCreate, db: Session = Depends(get_db)):
    if db.get(Business, payload.business_id) is None:
        raise HTTPException(status_code=404, detail=f"Business {payload.business_id} not found.")
    ok, message = validate_period(payload.period)
    if not ok:
        raise HTTPException(status_code=422, detail={"code": "period_invalid", "message": message})

    existing = db.scalar(
        select(Production).where(
            Production.business_id == payload.business_id,
            Production.period == payload.period,
        )
    )
    if existing is None:
        existing = Production(business_id=payload.business_id, period=payload.period)
        db.add(existing)
    existing.quantity = payload.quantity
    existing.unit = payload.unit
    existing.operating_hours = payload.operating_hours
    existing.electricity_kwh = payload.electricity_kwh
    db.commit()
    db.refresh(existing)
    return existing


@router.get("/{business_id}", response_model=list[ProductionRead])
def list_production(business_id: int, db: Session = Depends(get_db)):
    if db.get(Business, business_id) is None:
        raise HTTPException(status_code=404, detail=f"Business {business_id} not found.")
    return db.scalars(
        select(Production).where(Production.business_id == business_id).order_by(Production.period)
    ).all()
