"""Baseline-vs-actual impact comparison from stored records (Phase 3).

Both periods are recomputed from the business's own confirmed activities with
the same carbon_engine methodology, so the comparison is like-for-like.
A reduction is only claimed when both periods are complete under that
methodology; otherwise the affected quantities stay null with coded reasons.
Nothing here writes records: comparison is a read-only, reproducible view.
"""
from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.database_models import (
    Activity, Business, Document, Implementation, InvestmentPlan, Production,
)
from . import carbon_engine, industrial_engine
from .units import UnitConversionError, convert

_PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
FUEL_TYPES = {"diesel", "lpg", "petrol", "natural_gas"}


def _reason(code: str, message: str) -> dict:
    return {"code": code, "message": message}


def period_snapshot(db: Session, business_id: int, period: str) -> dict:
    """One reporting period from stored records: energy, fuel, production, emissions."""
    activities = db.scalars(
        select(Activity)
        .where(
            Activity.business_id == business_id,
            Activity.period == period,
            Activity.confirmed == True,  # noqa: E712
        )
        .order_by(Activity.id)
    ).all()

    electricity_kwh = 0.0
    has_electricity = False
    fuel_consumption = []
    activity_evidence = []
    blocked = []
    by_scope: dict[int, dict] = {}
    document_ids: list[int] = []

    for activity in activities:
        if activity.document_id and activity.document_id not in document_ids:
            document_ids.append(activity.document_id)
        calc = carbon_engine.calculate(activity.activity_type, activity.quantity, activity.unit, period)
        evidence_row = {
            "activity_id": activity.id,
            "activity_type": activity.activity_type,
            "quantity": activity.quantity,
            "unit": activity.unit,
            "document_id": activity.document_id,
            "source_type": activity.source_type,
            "classification": "confirmed_record",
            "calculation_status": calc.status,
            "factor_ids": [f.factor_id for f in calc.factors],
            "formula": calc.formula,
            "block_code": calc.block_code,
        }
        activity_evidence.append(evidence_row)
        if activity.activity_type == "grid_electricity":
            try:
                electricity_kwh += convert(activity.quantity, activity.unit, "kWh").value
                has_electricity = True
            except (TypeError, ValueError, UnitConversionError):
                blocked.append({"activity_id": activity.id, "code": "energy_unit_invalid",
                                "reason": "Electricity quantity cannot be converted to kWh."})
        if activity.activity_type in FUEL_TYPES:
            fuel_consumption.append({
                "activity_id": activity.id,
                "fuel_type": activity.activity_type,
                "quantity": activity.quantity,
                "unit": activity.unit,
            })
        if calc.status == "calculated":
            slot = by_scope.setdefault(calc.scope or 0, {"kg": 0.0, "gases": [], "activity_ids": []})
            slot["kg"] += calc.kg_co2e or 0.0
            slot["gases"].extend(e["gas"] for e in calc.emissions)
            slot["activity_ids"].append(activity.id)
        else:
            blocked.append({"activity_id": activity.id, "code": calc.block_code,
                            "reason": calc.block_reason})

    scope_detail = []
    for scope in sorted(by_scope):
        slot = by_scope[scope]
        scope_detail.append({
            "scope": scope,
            "scope_label": carbon_engine.SCOPE_LABELS.get(scope, f"Scope {scope}"),
            "emissions_label": carbon_engine.label_for_gases(slot["gases"]),
            "kg": slot["kg"],
            "t": slot["kg"] / 1000.0,
            "activity_ids": slot["activity_ids"],
        })
    total_kg = sum(slot["kg"] for slot in by_scope.values())

    production_rows = db.scalars(
        select(Production).where(Production.business_id == business_id, Production.period == period)
        .order_by(Production.id)
    ).all()
    production = None
    production_reasons = []
    if not production_rows:
        production_reasons.append(_reason("production_missing", "No production record for this period."))
    elif len(production_rows) > 1:
        production_reasons.append(_reason("duplicate_production_records", "Multiple production records for this period; none is chosen automatically."))
    else:
        row = production_rows[0]
        normalized = None
        if row.quantity is None or row.quantity <= 0:
            code = "production_zero" if row.quantity == 0 else "production_invalid"
            production_reasons.append(_reason(code, "Production quantity is missing or not positive."))
        else:
            normalized = industrial_engine.normalize_production_quantity(row.quantity, row.unit)
            if normalized is None:
                production_reasons.append(_reason("invalid_production_unit", f"Production unit '{row.unit}' has no verified normalization."))
        production = {
            "production_record_id": row.id,
            "quantity": row.quantity,
            "unit": row.unit,
            "normalized_quantity": normalized[0] if normalized else None,
            "normalized_unit": normalized[1] if normalized else None,
            "operating_hours_recorded": row.operating_hours,
        }

    intensity_value = None
    intensity_unit = None
    if has_electricity and production and production["normalized_quantity"]:
        intensity_value = electricity_kwh / production["normalized_quantity"]
        intensity_unit = f"kWh/{production['normalized_unit']}"

    tariff = None
    tariff_source = None
    if document_ids:
        for document in db.scalars(select(Document).where(Document.id.in_(document_ids)).order_by(Document.id)).all():
            confirmed = (document.confirmed_values or {}).get("energy_tariff")
            if confirmed is not None:
                tariff, tariff_source = confirmed, f"document:{document.id}.confirmed_values.energy_tariff"

    return {
        "period": period,
        "electricity_kwh": electricity_kwh if has_electricity else None,
        "fuel_consumption": fuel_consumption,
        "production": production,
        "production_reasons": production_reasons,
        "energy_intensity_value": intensity_value,
        "energy_intensity_unit": intensity_unit,
        "emissions_by_scope": scope_detail,
        "total_kg": total_kg if activities else None,
        "total_emissions_label": carbon_engine.label_for_gases(
            [g for slot in by_scope.values() for g in slot["gases"]]
        ) if by_scope else None,
        "blocked_activities": blocked,
        "activity_evidence": activity_evidence,
        "document_ids": document_ids,
        "tariff_inr_per_kwh": tariff,
        "tariff_source": tariff_source,
        "classification": "derived_from_confirmed_records",
    }


def _implementation_link(db: Session, business_id: int, implementation_id: int | None) -> dict | None:
    if implementation_id is None:
        return None
    row = db.get(Implementation, implementation_id)
    if row is None or row.business_id != business_id:
        return {"implementation_id": implementation_id, "found": False,
                "classification": "not_found_in_business"}
    plan = db.get(InvestmentPlan, row.plan_id)
    selected = (plan.result_payload or {}).get("selected") if plan else None
    totals = (plan.result_payload or {}).get("totals") if plan else None
    return {
        "implementation_id": row.id,
        "found": True,
        "plan_id": row.plan_id,
        "status": row.status,
        "implementation_date": (row.payload or {}).get("implementation_date"),
        "actual_cost_inr": (row.payload or {}).get("actual_cost_inr"),
        "evidence_references": (row.payload or {}).get("evidence_references") or [],
        "estimated_investment_inr": (totals or {}).get("investment_inr") if totals else None,
        "estimated_annual_energy_savings_kwh": (totals or {}).get("annual_energy_savings_kwh") if totals else None,
        "estimated_annual_savings_inr": (totals or {}).get("annual_net_savings_inr") if totals else None,
        "estimated_annual_carbon_reduction_kg": (totals or {}).get("annual_carbon_reduction_kg") if totals else None,
        "selected_projects": [
            {"project_id": p.get("project_id"), "name": p.get("name"),
             "recommendation_id": p.get("recommendation_id")}
            for p in (selected or [])
        ],
        "classification": "user_reported_implementation_not_independently_verified",
    }


def compare(db: Session, business_id: int, baseline_period: str, current_period: str,
            implementation_id: int | None = None) -> dict:
    reasons: list[dict] = []
    business = db.get(Business, business_id)
    baseline = period_snapshot(db, business_id, baseline_period)
    current = period_snapshot(db, business_id, current_period)

    periods_valid = bool(_PERIOD_RE.match(baseline_period or "") and _PERIOD_RE.match(current_period or ""))
    if not periods_valid:
        reasons.append(_reason("invalid_period", "Baseline and current periods must use YYYY-MM format."))
    elif not baseline_period < current_period:
        reasons.append(_reason("period_order", "Baseline period must be earlier than the current period."))

    for label, snap in (("baseline", baseline), ("current", current)):
        if _PERIOD_RE.match(snap["period"]) and snap["electricity_kwh"] is None:
            reasons.append(_reason(f"{label}_energy_missing",
                                   f"No confirmed grid-electricity activity in {label} period {snap['period']}."))
        if snap["blocked_activities"]:
            reasons.append(_reason(f"{label}_emissions_incomplete",
                                   f"{label} period has blocked activities excluded from emissions totals: "
                                   + ", ".join(sorted({str(b['code']) for b in snap['blocked_activities']})) + "."))

    emissions_comparable = (
        periods_valid and baseline_period < current_period
        and baseline["electricity_kwh"] is not None and current["electricity_kwh"] is not None
        and not baseline["blocked_activities"] and not current["blocked_activities"]
        and baseline["total_kg"] is not None and current["total_kg"] is not None
    )

    def _prod_ok(snap):
        p = snap["production"]
        return bool(p and p["normalized_quantity"] and p["normalized_unit"] and not snap["production_reasons"])

    intensity_comparable = False
    if _prod_ok(baseline) and _prod_ok(current):
        if baseline["production"]["normalized_unit"] == current["production"]["normalized_unit"]:
            intensity_comparable = (
                baseline["electricity_kwh"] is not None and current["electricity_kwh"] is not None
            )
        else:
            reasons.append(_reason("production_units_incomparable",
                                   "Baseline and current production use different normalized units; intensity comparison is not claimed."))
    else:
        for label, snap in (("baseline", baseline), ("current", current)):
            for r in snap["production_reasons"]:
                reasons.append(_reason(f"{label}_{r['code']}", f"{label}: {r['message']}"))

    if emissions_comparable and intensity_comparable:
        status = "comparable"
    elif emissions_comparable or intensity_comparable:
        status = "partial"
    else:
        status = "incomparable"

    absolute_reduction = None
    percent_reduction = None
    direction = None
    if emissions_comparable:
        absolute_reduction = baseline["total_kg"] - current["total_kg"]
        if baseline["total_kg"] > 0:
            percent_reduction = absolute_reduction / baseline["total_kg"] * 100
        else:
            reasons.append(_reason("zero_baseline_emissions",
                                   "Baseline emissions are zero; percentage reduction is undefined and stays null."))
        direction = "reduction" if absolute_reduction > 0 else ("increase" if absolute_reduction < 0 else "no_change")

    intensity_reduction_percent = None
    production_normalized_saving_kwh = None
    if intensity_comparable:
        b_int, c_int = baseline["energy_intensity_value"], current["energy_intensity_value"]
        if b_int:
            intensity_reduction_percent = (b_int - c_int) / b_int * 100
        production_normalized_saving_kwh = (
            b_int * current["production"]["normalized_quantity"] - current["electricity_kwh"]
        )

    measured_financial = None
    if production_normalized_saving_kwh is not None and current["tariff_inr_per_kwh"]:
        measured_financial = production_normalized_saving_kwh * current["tariff_inr_per_kwh"]

    implementation = _implementation_link(db, business_id, implementation_id)
    estimated_vs_measured = {
        "estimated_annual_energy_savings_kwh": implementation["estimated_annual_energy_savings_kwh"] if implementation and implementation.get("found") else None,
        "estimated_annual_carbon_reduction_kg": implementation["estimated_annual_carbon_reduction_kg"] if implementation and implementation.get("found") else None,
        "measured_period_energy_saving_kwh": production_normalized_saving_kwh,
        "measured_period_classification": (
            "calculated_from_confirmed_records_for_compared_periods_not_independently_verified"
            if production_normalized_saving_kwh is not None else None
        ),
        "measured_period_financial_savings_inr": measured_financial,
        "note": "Estimates come from the saved optimizer plan; measured values are calculated only from the two compared stored periods and are not annualized.",
    }

    return {
        "business_id": business_id,
        "business_name": business.name if business else None,
        "industry": business.sector if business else None,
        "manufacturing_process": business.manufacturing_process if business else None,
        "status": status,
        "emissions_comparable": emissions_comparable,
        "intensity_comparable": intensity_comparable,
        "reasons": reasons,
        "baseline": baseline,
        "current": current,
        "impact": {
            "absolute_reduction_kg": absolute_reduction,
            "percent_reduction": percent_reduction,
            "direction": direction,
            "classification": "calculated_comparison_of_confirmed_records" if emissions_comparable else None,
            "note": "Absolute emissions reduction = baseline emissions - current emissions, recomputed with the same methodology for both periods. Negative values are increases and are reported honestly.",
        },
        "intensity_impact": {
            "baseline_intensity": baseline["energy_intensity_value"],
            "current_intensity": current["energy_intensity_value"],
            "intensity_unit": baseline["energy_intensity_unit"] if intensity_comparable else None,
            "intensity_reduction_percent": intensity_reduction_percent,
            "production_normalized_saving_kwh": production_normalized_saving_kwh,
            "note": "Intensity (production-normalized) improvement is reported separately from absolute energy/emissions change.",
        },
        "estimated_vs_measured": estimated_vs_measured,
        "implementation": implementation,
        "independently_verified": False,
        "methodology": (
            "Both periods recomputed from confirmed stored activities via carbon_engine "
            "(period-matched published factors, GWP100). Blocked activities exclude the "
            "period from a claimed reduction. Fuel quantities are reported as recorded; "
            "fuel emissions use the same per-activity calculation where a factor exists."
        ),
    }


def lifecycle_status(implementation_status: str | None, *, has_impact_evidence: bool = False) -> str:
    """Map stored implementation statuses to the Phase 3 lifecycle labels."""
    mapping = {
        "planned": "selected",
        "financing_preparation": "financing_preparation",
        "approved_by_business": "approved_by_business",
        "implementation_in_progress": "implementation_in_progress",
        "implemented": "implemented",
        "awaiting_performance_evidence": "impact_unavailable",
        "evidence_available": "impact_measured" if has_impact_evidence else "impact_unavailable",
    }
    return mapping.get(implementation_status or "", "selected")
