from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..engines import carbon_engine, validation_engine
from ..models.database_models import Activity, Business, CalculationHistory
from ..models.schemas import CalculateRequest

router = APIRouter(prefix="/api/emissions", tags=["emissions"])


@router.post("/calculate")
def calculate(payload: CalculateRequest, db: Session = Depends(get_db)):
    if payload.activity_id is not None:
        activity = db.get(Activity, payload.activity_id)
        if activity is None:
            raise HTTPException(status_code=404, detail=f"Activity {payload.activity_id} not found.")
        if payload.business_id is not None and activity.business_id != payload.business_id:
            raise HTTPException(404, "Activity not found in this business.")
        if not payload.persist:
            return {"activity_id": activity.id, **carbon_engine.calculate(
                activity.activity_type, activity.quantity, activity.unit, activity.period).to_dict()}
        result = carbon_engine.calculate_and_store(db, activity)
        return {"activity_id": activity.id, **result.to_dict()}

    if not payload.activity_type or payload.quantity is None or not payload.unit or not payload.period:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "incomplete_request",
                "message": "Provide activity_id, or activity_type + quantity + unit + period.",
            },
        )

    if payload.persist:
        if payload.business_id is None:
            raise HTTPException(
                status_code=422,
                detail={"code": "business_required", "message": "business_id is required to persist an activity."},
            )
        if db.get(Business, payload.business_id) is None:
            raise HTTPException(status_code=404, detail=f"Business {payload.business_id} not found.")
        outcome = validation_engine.validate_activity(
            db,
            business_id=payload.business_id,
            activity_type=payload.activity_type,
            quantity=payload.quantity,
            unit=payload.unit,
            period=payload.period,
        )
        if not outcome["valid"]:
            raise HTTPException(
                status_code=422,
                detail={"code": "validation_failed", "errors": outcome["errors"], "warnings": outcome["warnings"]},
            )
        activity = Activity(
            business_id=payload.business_id,
            activity_type=outcome["resolved_activity_type"],
            period=payload.period,
            quantity=payload.quantity,
            unit=payload.unit,
            source_type="manual",
            validation_status="validated",
            confirmed=True,
            original_quantity=payload.quantity,
            original_unit=payload.unit,
        )
        db.add(activity)
        db.commit()
        db.refresh(activity)
        result = carbon_engine.calculate_and_store(db, activity)
        return {"activity_id": activity.id, **result.to_dict()}

    result = carbon_engine.calculate(
        payload.activity_type, payload.quantity, payload.unit, payload.period
    )
    return result.to_dict()


@router.get("/summary")
def summary(business_id: int, db: Session = Depends(get_db)):
    if db.get(Business, business_id) is None:
        raise HTTPException(status_code=404, detail=f"Business {business_id} not found.")
    return carbon_engine.emissions_summary(db, business_id)


@router.get("/history")
def history(business_id: int, activity_id: int, db: Session = Depends(get_db)):
    activity = db.get(Activity, activity_id)
    if activity is None or activity.business_id != business_id:
        raise HTTPException(404, "Activity not found in this business.")
    return [{"id": row.id, "created_at": row.created_at, **row.payload} for row in
        db.scalars(select(CalculationHistory).where(CalculationHistory.activity_id == activity_id,
        CalculationHistory.business_id == business_id).order_by(CalculationHistory.id)).all()]
