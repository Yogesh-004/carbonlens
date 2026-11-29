"""Validation and correction rules for activity data and extractions."""
from __future__ import annotations

import re
import math

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.database_models import Activity, Business, Document
from . import carbon_engine, data_registry as registry
from .units import dimension_of, normalize_unit

PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
MAX_MONTHLY_KWH = 5_000_000
MAX_MONTHLY_FUEL_KG = 1_000_000


def _error(code: str, message: str) -> dict:
    return {"code": code, "message": message}


def validate_activity(
    db: Session,
    *,
    business_id: int | None,
    activity_type: str,
    quantity: float | None,
    unit: str | None,
    period: str | None,
    document_id: int | None = None,
    exclude_activity_id: int | None = None,
) -> dict:
    errors: list[dict] = []
    warnings: list[str] = []

    if business_id is None:
        errors.append(_error("business_required", "A business must be selected."))
    elif db.get(Business, business_id) is None:
        errors.append(_error("business_not_found", f"Business {business_id} does not exist."))

    resolved = carbon_engine.resolve_activity_type(activity_type or "")
    if document_id is not None:
        document = db.get(Document, document_id)
        if document is None or document.business_id != business_id:
            errors.append(_error("document_mismatch", "Document must belong to the selected business."))
    if not resolved:
        errors.append(_error("activity_required", "An activity type is required."))

    if quantity is None:
        errors.append(_error("quantity_required", "A quantity is required."))
    else:
        try:
            quantity = float(quantity)
        except (TypeError, ValueError):
            errors.append(_error("quantity_invalid", "Quantity must be numeric."))
            quantity = None
        else:
            if not math.isfinite(quantity) or quantity <= 0:
                errors.append(_error("quantity_not_positive", "Quantity must be greater than zero."))
            elif resolved == "grid_electricity" and quantity > MAX_MONTHLY_KWH:
                warnings.append(
                    f"Electricity quantity {quantity:,.0f} kWh is unusually large for one month; review the unit."
                )
            elif dimension_of(unit or "") == "mass" and quantity > MAX_MONTHLY_FUEL_KG:
                warnings.append("Fuel quantity is unusually large for one month; review the unit.")

    if not unit:
        errors.append(_error("unit_required", "A unit is required."))
    else:
        try:
            unit = normalize_unit(unit)
        except Exception:
            errors.append(_error("unit_invalid", f"Unit '{unit}' is not recognised."))
        else:
            if dimension_of(unit) is None:
                errors.append(_error("unit_invalid", f"Unit '{unit}' is not recognised."))

    if not period:
        errors.append(_error("period_required", "A reporting period is required (YYYY-MM)."))
    elif not PERIOD_RE.match(period):
        errors.append(_error("period_invalid", "Reporting period must use YYYY-MM format."))

    if not errors and business_id is not None:
        duplicate_query = select(Activity).where(
            Activity.business_id == business_id,
            Activity.activity_type == resolved,
            Activity.period == period,
            Activity.unit == unit,
        )
        if exclude_activity_id is not None:
            duplicate_query = duplicate_query.where(Activity.id != exclude_activity_id)
        for candidate in db.scalars(duplicate_query).all():
            if candidate.quantity is not None and quantity is not None:
                if abs(candidate.quantity - quantity) <= max(1e-6, abs(quantity) * 1e-9):
                    errors.append(
                        _error(
                            "duplicate_activity",
                            "An identical activity already exists for this business, "
                            "period and quantity.",
                        )
                    )
                    break

    preview = None
    if not errors:
        preview = carbon_engine.calculate(resolved, quantity, unit, period).to_dict()
        if preview["status"] != "calculated":
            warnings.append(preview.get("block_reason") or "Calculation is not available.")
        else:
            warnings.extend(preview.get("warnings") or [])

    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "resolved_activity_type": resolved,
        "calculation_preview": preview,
    }


def validate_extraction(fields: dict) -> dict:
    """Structural checks on a Gemini extraction result before confirmation."""
    errors: list[dict] = []
    warnings: list[str] = []

    document_type = (fields.get("document_type") or "").strip().lower()
    allowed = {
        "electricity_bill",
        "diesel_bill",
        "lpg_bill",
        "petrol_receipt",
        "material_invoice",
        "production_record",
        "unknown",
    }
    if not document_type:
        errors.append(_error("document_type_missing", "Document type is missing."))
    elif document_type not in allowed:
        warnings.append(f"Document type '{document_type}' is not in the supported list.")

    items = fields.get("line_items") or []
    if not items and document_type != 'production_record':
        errors.append(_error("line_items_missing", "No invoice line items were extracted."))
    if document_type == 'production_record':
        if not fields.get('production_quantity') or fields['production_quantity'] <= 0:
            errors.append(_error('production_quantity_missing', 'Production quantity must be positive.'))
        if not fields.get('production_unit'):
            errors.append(_error('production_unit_missing', 'Production unit is required.'))

    for index, item in enumerate(items, start=1):
        quantity = item.get("quantity")
        if quantity is None:
            errors.append(_error("line_quantity_missing", f"Line {index}: quantity is missing."))
        elif quantity < 0:
            errors.append(_error("line_quantity_negative", f"Line {index}: quantity is negative."))
        elif quantity == 0:
            errors.append(_error("line_quantity_zero", f"Line {index}: quantity is zero."))
        if not item.get("unit"):
            errors.append(_error("line_unit_missing", f"Line {index}: unit is missing."))
        if not item.get("activity_type"):
            errors.append(_error("line_activity_missing", f"Line {index}: activity type is missing."))
        if item.get("activity_type"):
            resolved = carbon_engine.resolve_activity_type(item["activity_type"])
            rows = registry.factors_by_activity().get(resolved, [])
            if not rows:
                warnings.append(
                    f"Line {index}: no emission factor is registered for '{resolved}'; "
                    "the line will be stored but cannot be calculated."
                )
            elif not any(f.is_available for f in rows):
                warnings.append(
                    f"Line {index}: factor for '{resolved}' is marked unavailable; "
                    "the line will be stored but cannot be calculated."
                )

    for key in ("billing_period_start", "billing_period_end", "invoice_date"):
        value = fields.get(key)
        if value and not re.match(r"^\d{4}-\d{2}(-\d{2})?$", str(value)):
            errors.append(_error("date_invalid", f"{key} must be YYYY-MM or YYYY-MM-DD."))

    return {"valid": not errors, "errors": errors, "warnings": warnings}


def validate_period(period: str) -> tuple[bool, str | None]:
    if not period or not PERIOD_RE.match(period):
        return False, "Reporting period must use YYYY-MM format."
    try:
        registry.indian_financial_year(period)
    except ValueError as exc:
        return False, str(exc)
    return True, None
