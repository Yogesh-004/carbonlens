"""Evidence assembled from persisted business records, never demo defaults."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..database import get_db
from ..models.database_models import Activity, Business, Production, Passport, Document, Equipment, InvestmentPlan
from ..engines.units import convert

router = APIRouter(prefix="/api/businesses", tags=["evidence"])


@router.get("/{business_id}/evidence")
def evidence(business_id: int, db: Session = Depends(get_db)):
    if db.get(Business, business_id) is None:
        raise HTTPException(404, "Business not found.")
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
        tariff = (document.raw_extraction or {}).get('energy_tariff')
        if tariff is not None:
            tariffs.append({'value': tariff, 'document_id': document.id, 'status': 'extracted_tariff_requires_review'})
    equipment = db.scalars(select(Equipment).where(Equipment.business_id == business_id)).all()
    return {"tariff_candidates": tariffs,
            "equipment": [{"equipment_type": e.equipment_type, "rated_power_kw": e.rated_power_kw,
                "age_years": e.age_years, "operating_hours_per_day": e.operating_hours_per_day} for e in equipment],
            "periods": [periods[p] for p in sorted(periods)],
            "passports": [p.payload for p in passports]}
