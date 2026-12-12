from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..engines import validation_engine
from ..engines.units import UnitConversionError, convert, supported_units
from ..models.database_models import User
from ..models.schemas import UnitConvertRequest, ValidationRequest
from ..security import assert_business_access, get_current_user

router = APIRouter(prefix="/api", tags=["validation"])


@router.post("/validation/activity")
def validate_activity(payload: ValidationRequest, db: Session = Depends(get_db),
                      user: User | None = Depends(get_current_user)):
    if payload.business_id is not None:
        assert_business_access(db, user, payload.business_id)
    outcome = validation_engine.validate_activity(
        db,
        business_id=payload.business_id,
        activity_type=payload.activity_type,
        quantity=payload.quantity,
        unit=payload.unit,
        period=payload.period,
        document_id=payload.document_id,
    )
    return outcome


@router.post("/units/convert")
def convert_unit(payload: UnitConvertRequest):
    try:
        result = convert(payload.value, payload.from_unit, payload.to_unit)
    except UnitConversionError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": exc.reason, "message": str(exc)},
        ) from exc
    return {
        "input": {"value": payload.value, "unit": payload.from_unit},
        "output": {"value": result.value, "unit": result.to_unit},
        "factor": result.factor,
    }


@router.get("/units")
def list_units():
    return {
        "dimensions": supported_units(),
        "note": "Conversions are only performed within a physical dimension. Cross-dimension "
        "conversions require a verified density or calorific value.",
    }
