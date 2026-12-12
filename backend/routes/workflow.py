"""Evidence assembled from persisted business records, never demo defaults."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..database import get_db
from ..models.database_models import Activity, Business, Production, Passport, Document, Equipment, InvestmentPlan, User
from ..engines import impact_engine, industrial_engine
from ..engines.units import convert
from ..security import assert_business_access, get_current_user

router = APIRouter(prefix="/api/businesses", tags=["evidence"])


@router.get("/{business_id}/energy-intensity")
def energy_intensity(
    business_id: int,
    granularity: Literal["monthly", "yearly"] = Query(default="monthly"),
    db: Session = Depends(get_db),
    user: User | None = Depends(get_current_user),
):
    assert_business_access(db, user, business_id)
    return industrial_engine.energy_intensity(db, business_id, granularity=granularity)


@router.get("/{business_id}/data-readiness")
def data_readiness(business_id: int, db: Session = Depends(get_db),
                   user: User | None = Depends(get_current_user)):
    assert_business_access(db, user, business_id)
    return industrial_engine.data_readiness(db, business_id)


@router.get("/{business_id}/impact")
def impact(
    business_id: int,
    baseline_period: str = Query(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    current_period: str = Query(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    implementation_id: int | None = None,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_current_user),
):
    assert_business_access(db, user, business_id)
    if implementation_id is not None:
        from ..models.database_models import Implementation
        item = db.get(Implementation, implementation_id)
        if item is None or item.business_id != business_id:
            raise HTTPException(404, "Implementation not found in this business.")
    return impact_engine.compare(db, business_id, baseline_period, current_period, implementation_id)


@router.get("/{business_id}/evidence")
def evidence(business_id: int, db: Session = Depends(get_db), user: User | None = Depends(get_current_user)):
    assert_business_access(db, user, business_id)
    periods = {}
    activities = db.scalars(select(Activity).where(
        Activity.business_id == business_id, Activity.activity_type == "grid_electricity",
        Activity.confirmed == True)).all()
    for activity in activities:
        row = periods.setdefault(activity.period, {"period": activity.period, "electricity_kwh": 0,
                                                   "activity_ids": [], "document_ids": []})
        try:
            row["electricity_kwh"] += convert(activity.quantity, activity.unit, "kWh").value
        except ValueError:
            continue
        row["activity_ids"].append(activity.id)
        if activity.document_id and activity.document_id not in row["document_ids"]:
            row["document_ids"].append(activity.document_id)
    for production in db.scalars(select(Production).where(Production.business_id == business_id)):
        if production.period in periods:
            periods[production.period].update(production_quantity=production.quantity,
                                              production_unit=production.unit)
    passports = db.scalars(select(Passport).where(Passport.business_id == business_id)
                          .order_by(Passport.id.desc())).all()
    tariffs = []
    for document in db.scalars(select(Document).where(Document.business_id == business_id, Document.status == 'confirmed')):
        confirmed_tariff = (document.confirmed_values or {}).get('energy_tariff')
        if confirmed_tariff is not None:
            tariffs.append({'value': confirmed_tariff, 'document_id': document.id,
                            'status': 'confirmed_document_field', 'category': 'user_provided',
                            'verification_status': 'confirmed_document_field',
                            'source': f'document:{document.id}.confirmed_values.energy_tariff',
                            'last_updated': (document.confirmed_values or {}).get('confirmed_at')})
            continue
        tariff = (document.raw_extraction or {}).get('energy_tariff')
        if tariff is not None:
            tariffs.append({'value': tariff, 'document_id': document.id,
                            'status': 'extracted_tariff_requires_review',
                            'category': 'extracted_unconfirmed',
                            'verification_status': 'extracted_tariff_requires_review',
                            'source': f'document:{document.id}.raw_extraction.energy_tariff',
                            'last_updated': None})
    equipment = db.scalars(select(Equipment).where(Equipment.business_id == business_id)).all()
    return {"tariff_candidates": tariffs,
            "equipment": [{"id": e.id, "equipment_type": e.equipment_type, "quantity": e.quantity,
                "rated_power_kw": e.rated_power_kw,
                "age_years": e.age_years, "operating_hours_per_day": e.operating_hours_per_day} for e in equipment],
            "periods": [periods[p] for p in sorted(periods)],
            "passports": [p.payload for p in passports]}
