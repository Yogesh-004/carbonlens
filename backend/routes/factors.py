from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..engines import carbon_engine, data_registry as registry
from ..models.database_models import EmissionFactor
from ..models.schemas import FactorRead

router = APIRouter(prefix="/api/factors", tags=["factors"])


def _to_read(row: EmissionFactor) -> FactorRead:
    available = row.factor_value is not None and (
        (row.verification_status or "").lower() != "unavailable"
    )
    return FactorRead(
        factor_id=row.factor_id or str(row.id),
        activity_type=row.activity_type,
        scope=row.scope,
        factor_value=row.factor_value,
        input_unit=row.input_unit,
        output_unit=row.output_unit,
        gas=row.gas,
        geography=row.geography,
        reporting_year=row.reporting_year,
        source_organization=row.source_organization,
        source_document=row.source_document,
        source_url=row.source_url,
        source_reference=row.source_reference,
        version=row.version,
        boundary=row.boundary,
        verification_status=row.verification_status,
        available=available,
        notes=None if available else "Marked unavailable in the reference pack; calculation is blocked.",
    )


@router.get("", response_model=list[FactorRead])
def list_factors(
    db: Session = Depends(get_db),
    activity_type: str | None = None,
    scope: int | None = None,
    available_only: bool = False,
):
    query = select(EmissionFactor).order_by(
        EmissionFactor.activity_type, EmissionFactor.reporting_year, EmissionFactor.factor_id
    )
    if activity_type:
        query = query.where(
            EmissionFactor.activity_type == carbon_engine.resolve_activity_type(activity_type)
        )
    if scope is not None:
        query = query.where(EmissionFactor.scope == scope)
    rows = db.scalars(query).all()
    result = [_to_read(row) for row in rows]
    if available_only:
        result = [row for row in result if row.available]
    return result


@router.get("/by-activity")
def factors_by_activity(
    activity_type: str = Query(...),
    period: str | None = None,
):
    resolved = carbon_engine.resolve_activity_type(activity_type)
    if period:
        factors, error = carbon_engine.select_factors(resolved, period)
        return {
            "activity_type": resolved,
            "period": period,
            "financial_year": None
            if error == "invalid_period"
            else registry.indian_financial_year(period),
            "block_code": error,
            "factors": [
                {
                    "factor_id": f.factor_id,
                    "gas": f.gas,
                    "factor_value": f.factor_value,
                    "input_unit": f.input_unit,
                    "output_unit": f.output_unit,
                    "scope": f.scope,
                    "reporting_year": f.reporting_year,
                    "available": f.is_available,
                    "verification_status": f.verification_status,
                }
                for f in factors
            ],
            "available_years": registry.available_years(resolved),
        }
    rows = registry.factors_by_activity().get(resolved, [])
    return {
        "activity_type": resolved,
        "period": None,
        "block_code": None if rows else "no_factor",
        "factors": [
            {
                "factor_id": f.factor_id,
                "gas": f.gas,
                "factor_value": f.factor_value,
                "input_unit": f.input_unit,
                "output_unit": f.output_unit,
                "scope": f.scope,
                "reporting_year": f.reporting_year,
                "available": f.is_available,
                "verification_status": f.verification_status,
            }
            for f in rows
        ],
        "available_years": registry.available_years(resolved),
    }


@router.get("/{factor_id}", response_model=FactorRead)
def get_factor(factor_id: str, db: Session = Depends(get_db)):
    row = db.scalar(select(EmissionFactor).where(EmissionFactor.factor_id == factor_id))
    if row is None and factor_id.isdigit():
        row = db.get(EmissionFactor, int(factor_id))
    if row is None:
        raise HTTPException(status_code=404, detail=f"Factor '{factor_id}' not found.")
    return _to_read(row)
