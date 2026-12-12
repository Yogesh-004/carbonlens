"""Deterministic carbon accounting.

Every calculation is derived from an activity record and a published factor
row. When the reference pack has no verified factor, the result is explicitly
blocked instead of returning zero or an estimate.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any
import math

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..models.database_models import Activity, Emission, EmissionFactor, CalculationHistory
from . import data_registry as registry
from .units import UnitConversionError, convert, dimension_of

ALIASES = {
    "electricity": "grid_electricity",
    "grid": "grid_electricity",
    "grid_electricity": "grid_electricity",
    "power": "grid_electricity",
    "diesel": "diesel",
    "hsd": "diesel",
    "diesel_hsd": "diesel",
    "petrol": "petrol",
    "ms": "petrol",
    "motor_spirit": "petrol",
    "lpg": "lpg",
    "natural_gas": "natural_gas",
    "naturalgas": "natural_gas",
    # NOTE: the ambiguous bare alias "gas" is deliberately NOT mapped.
    # "gas" could mean natural gas, LPG or another fuel; callers must
    # state the actual fuel (natural_gas, lpg, ...) explicitly.
    "cotton": "cotton_fibre",
    "cotton_fibre": "cotton_fibre",
    "cotton_yarn": "cotton_yarn",
    "polyester": "polyester_fibre",
    "polyester_fibre": "polyester_fibre",
    "polyester_yarn": "polyester_yarn",
    "steel": "steel",
    "paper_packaging": "paper_packaging",
    "plastic_packaging": "plastic_packaging",
    "road_freight": "road_freight",
    "freight": "road_freight",
}

SCOPE_LABELS = {1: "Scope 1", 2: "Scope 2", 3: "Scope 3"}


def label_for_gases(gases) -> str:
    """'CO2' only when every contributing gas row is CO2.

    CEA grid factors are CO2-only (Scope 2), so their numeric result is
    kg CO2. Scope 1 fuel factors cover CO2 + CH4 + N2O converted with
    GWP100, so their result is kg CO2e. Labels never change numbers.
    """
    values = [(g or "").strip().upper() for g in gases]
    return "CO2" if values and all(g == "CO2" for g in values) else "CO2e"


def resolve_activity_type(raw: str) -> str:
    key = (raw or "").strip().lower().replace("-", "_")
    key = "_".join(key.split())
    return ALIASES.get(key, key)


@dataclass
class FactorUse:
    factor_id: str
    db_id: int | None
    gas: str | None
    value: float | None
    input_unit: str | None
    output_unit: str | None
    scope: int | None
    source_organization: str | None
    source_document: str | None
    source_url: str | None
    source_reference: str | None
    reporting_year: str | None
    version: str | None
    geography: str | None
    verification_status: str | None


@dataclass
class CalculationResult:
    status: str
    activity_type: str
    scope: int | None = None
    quantity: float | None = None
    unit: str | None = None
    period: str | None = None
    normalized_quantity: float | None = None
    normalized_unit: str | None = None
    factors: list[FactorUse] = field(default_factory=list)
    emissions: list[dict[str, Any]] = field(default_factory=list)
    kg_co2e: float | None = None
    t_co2e: float | None = None
    emissions_label: str | None = None
    formula: str | None = None
    gwp_set: str | None = None
    warnings: list[str] = field(default_factory=list)
    block_reason: str | None = None
    block_code: str | None = None

    def to_dict(self) -> dict:
        payload = asdict(self)
        payload["factors"] = [asdict(f) for f in self.factors]
        return payload


def _factor_use(record: registry.FactorRecord, db_id: int | None = None) -> FactorUse:
    return FactorUse(
        factor_id=record.factor_id,
        db_id=db_id,
        gas=record.gas,
        value=record.factor_value,
        input_unit=record.input_unit,
        output_unit=record.output_unit,
        scope=record.scope,
        source_organization=record.source_organization,
        source_document=record.source_document,
        source_url=record.source_url,
        source_reference=record.source_reference,
        reporting_year=record.reporting_year,
        version=record.version,
        geography=record.geography,
        verification_status=record.verification_status,
    )


def select_factors(activity_type: str, period: str) -> tuple[list[registry.FactorRecord], str | None]:
    """Return the factor rows that apply to an activity and reporting period."""
    activity = resolve_activity_type(activity_type)
    candidates = registry.factors_by_activity().get(activity, [])
    if not candidates:
        return [], "no_factor"

    fy_specific = [f for f in candidates if registry.is_financial_year(f.reporting_year)]
    if fy_specific:
        try:
            fiscal_year = registry.indian_financial_year(period)
        except ValueError:
            return [], "invalid_period"
        matching = [f for f in candidates if f.reporting_year == fiscal_year]
        if not matching:
            return [], "period_mismatch"
        return matching, None
    return candidates, None


def _energy_in_tj(activity_type: str, quantity: float, unit: str) -> tuple[float | None, str | None, str | None]:
    """Convert a fuel quantity to TJ, or explain why it cannot be converted."""
    dimension = dimension_of(unit)
    if dimension == "energy":
        converted = convert(quantity, unit, "TJ")
        return converted.value, "TJ", None
    if dimension == "mass":
        ncv = registry.load_ncv().get(resolve_activity_type(activity_type))
        if not ncv or not ncv.get("ncv_mj_per_kg"):
            return None, None, "ncv_unavailable"
        mass_kg = convert(quantity, unit, "kg").value
        tj = mass_kg * float(ncv["ncv_mj_per_kg"]) / 1_000_000
        return tj, "TJ", None
    if dimension == "volume":
        return None, None, "density_required"
    return None, None, "unsupported_unit"


def calculate(
    activity_type: str,
    quantity: float,
    unit: str,
    period: str,
    factor_db_ids: dict[str, int] | None = None,
) -> CalculationResult:
    activity = resolve_activity_type(activity_type)
    result = CalculationResult(
        status="blocked",
        activity_type=activity,
        quantity=quantity,
        unit=unit,
        period=period,
    )

    if quantity is None or not math.isfinite(quantity) or quantity <= 0:
        result.block_reason = "Quantity must be greater than zero."
        result.block_code = "invalid_quantity"
        return result

    factors, error = select_factors(activity, period)
    if error == "no_factor":
        result.block_reason = (
            f"No emission factor is registered for activity '{activity}'. "
            "The activity is excluded from calculated totals."
        )
        result.block_code = "no_factor"
        return result
    if error == "period_mismatch":
        years = registry.available_years(activity)
        result.block_reason = (
            f"No factor is published for reporting period {period} "
            f"(financial year {registry.indian_financial_year(period)}). "
            f"Available factor years: {', '.join(years) or 'none'}. "
            "A historical factor is never substituted automatically."
        )
        result.block_code = "period_mismatch"
        return result
    if error == "invalid_period":
        result.block_reason = f"Invalid reporting period '{period}'; expected YYYY-MM."
        result.block_code = "invalid_period"
        return result

    unavailable = [f for f in factors if not f.is_available]
    if unavailable:
        first = unavailable[0]
        result.factors = [_factor_use(f, (factor_db_ids or {}).get(f.factor_id)) for f in factors]
        result.block_reason = (
            f"Factor '{first.factor_id}' for '{activity}' is marked unavailable in the "
            "reference pack. No emission value is produced."
        )
        result.block_code = "factor_unavailable"
        return result

    input_unit = factors[0].input_unit
    normalized_quantity = None
    normalized_unit = input_unit

    if factors[0].scope == 1 and input_unit == "TJ":
        normalized_quantity, normalized_unit, error = _energy_in_tj(activity, quantity, unit)
        if error:
            result.block_code = error
            result.block_reason = {
                "density_required": "Volume-based fuel needs a documented density; enter measured mass or net energy instead.",
                "ncv_unavailable": "No published net calorific value is available for this fuel.",
            }.get(error, "Unsupported fuel unit.")
            return result
        if dimension_of(unit) == "mass":
            ncv = registry.load_ncv()[activity]
            result.warnings.append(f"Mass converted using IPCC default NCV {ncv['ncv_mj_per_kg']} MJ/kg; source: {ncv['source_url']}")
    elif activity == "grid_electricity" or dimension_of(input_unit or "") == "energy":
        try:
            conversion = convert(quantity, unit, input_unit)
        except UnitConversionError as exc:
            result.block_reason = str(exc)
            result.block_code = exc.reason
            return result
        normalized_quantity = conversion.value
        normalized_unit = conversion.to_unit
    elif dimension_of(input_unit or "") == "mass":
        try:
            conversion = convert(quantity, unit, input_unit)
        except UnitConversionError as exc:
            result.block_reason = str(exc)
            result.block_code = exc.reason
            return result
        normalized_quantity = conversion.value
        normalized_unit = conversion.to_unit
    else:
        result.block_reason = f"Unsupported factor input unit '{input_unit}'."
        result.block_code = "unsupported_factor_unit"
        return result

    result.normalized_quantity = normalized_quantity
    result.normalized_unit = normalized_unit
    result.factors = [_factor_use(f, (factor_db_ids or {}).get(f.factor_id)) for f in factors]
    result.scope = factors[0].scope

    gwp_set = registry.load_gwp_set()
    gwp_values = gwp_set.get("values", {})
    result.gwp_set = gwp_set.get("version")

    emissions: list[dict[str, Any]] = []
    total_kg = 0.0
    parts: list[str] = []

    for factor in factors:
        if factor.factor_value is None:
            continue
        gas = (factor.gas or "").upper()
        if gas not in gwp_values:
            result.warnings.append(f"Gas '{factor.gas}' has no documented GWP; row skipped.")
            continue
        kg_gas = float(factor.factor_value) * normalized_quantity
        kg_co2e = kg_gas * float(gwp_values[gas])
        total_kg += kg_co2e
        emissions.append(
            {
                "factor_id": factor.factor_id,
                "gas": gas,
                "kg_gas": kg_gas,
                "gwp": float(gwp_values[gas]),
                "kg_co2e": kg_co2e,
                "factor_value": factor.factor_value,
                "factor_unit": factor.output_unit,
                "scope": factor.scope,
            }
        )
        parts.append(
            f"{normalized_quantity:.6g} {normalized_unit} x {factor.factor_value:g} "
            f"{factor.output_unit}/{normalized_unit} = {kg_gas:.6g} kg {gas}"
        )

    if not emissions:
        result.block_reason = "No gas-specific factor row could be applied."
        result.block_code = "no_applicable_gas"
        return result

    result.status = "calculated"
    result.emissions = emissions
    result.kg_co2e = total_kg
    result.t_co2e = total_kg / 1000.0
    result.emissions_label = label_for_gases(e["gas"] for e in emissions)
    if result.emissions_label == "CO2":
        result.formula = (
            " + ".join(parts)
            + f"; CO2 = sum(kg CO2 x GWP100) = {total_kg:.6g} kg CO2 "
            + f"({result.gwp_set}; CO2-only factor, GWP=1, so the numeric "
            "value also equals kg CO2e for this factor)."
        )
    else:
        result.formula = (
            " + ".join(parts)
            + f"; CO2e = sum(kg gas x GWP100) = {total_kg:.6g} kg CO2e "
            + f"({result.gwp_set})."
        )

    if any((f.verification_status or "") == "published_reference" for f in factors):
        result.warnings.append(
            "Factor is a published reference value, not a site-measured value."
        )
    if result.scope == 2 and any(f.gas == "CO2" for f in factors):
        result.warnings.append(
            "CEA grid factor is CO2-only; CO2e equals CO2 for this factor."
        )
    if result.scope == 1:
        result.warnings.append(
            "Fuel factors cover stationary combustion only; mobile combustion is excluded."
        )
    return result


def factor_db_map(db: Session, factor_ids: list[str]) -> dict[str, int]:
    if not factor_ids:
        return {}
    rows = db.scalars(
        select(EmissionFactor).where(EmissionFactor.factor_id.in_(factor_ids))
    ).all()
    return {row.factor_id: row.id for row in rows if row.factor_id}


def calculate_and_store(db: Session, activity: Activity, *, commit: bool = True) -> CalculationResult:
    factors, _ = select_factors(activity.activity_type, activity.period)
    db_map = factor_db_map(db, [f.factor_id for f in factors])
    result = calculate(
        activity.activity_type,
        activity.quantity,
        activity.unit,
        activity.period,
        factor_db_ids=db_map,
    )

    db.add(CalculationHistory(activity_id=activity.id, business_id=activity.business_id,
        payload={"calculation_version": "carbon-v2", "quantity": activity.quantity,
                 "unit": activity.unit, "period": activity.period, "result": result.to_dict()}))
    db.execute(delete(Emission).where(Emission.activity_id == activity.id))

    if result.status == "calculated":
        for row in result.emissions:
            db.add(
                Emission(
                    activity_id=activity.id,
                    factor_id=db_map.get(row["factor_id"]),
                    scope=row["scope"] or result.scope or 0,
                    kg_co2e=row["kg_co2e"],
                    gas=row["gas"],
                    kg_gas=row["kg_gas"],
                    factor_value_used=row["factor_value"],
                    factor_unit=row["factor_unit"],
                    factor_code=row["factor_id"],
                    factor_version=result.factors[0].version if result.factors else None,
                    formula=result.formula,
                    gwp_set=result.gwp_set,
                )
            )
        activity.validation_status = "calculated"
        activity.validation_notes = result.warnings
    else:
        activity.validation_status = "blocked"
        activity.validation_notes = [result.block_reason] + result.warnings
    if commit:
        db.commit()
    else:
        db.flush()
    return result


def emissions_summary(db: Session, business_id: int) -> dict:
    factor_refs = {f.factor_id: f for f in registry.load_factors()}
    activities = db.scalars(
        select(Activity).where(Activity.business_id == business_id).order_by(Activity.period)
    ).all()
    activity_ids = [a.id for a in activities]
    emissions = (
        db.scalars(select(Emission).where(Emission.activity_id.in_(activity_ids))).all()
        if activity_ids
        else []
    )
    by_activity: dict[int, list[Emission]] = {}
    for emission in emissions:
        by_activity.setdefault(emission.activity_id, []).append(emission)

    totals_by_scope: dict[str, float] = {}
    gases_by_scope: dict[int, list[str]] = {}
    by_month: dict[str, float] = {}
    gases_by_month: dict[str, list[str]] = {}
    by_type: dict[str, float] = {}
    gases_by_type: dict[str, list[str]] = {}
    rows = []
    blocked = []

    for activity in activities:
        rows_for_activity = by_activity.get(activity.id, [])
        if rows_for_activity:
            kg = sum(e.kg_co2e for e in rows_for_activity)
            scope = rows_for_activity[0].scope
            totals_by_scope[SCOPE_LABELS.get(scope, f"Scope {scope}")] = (
                totals_by_scope.get(SCOPE_LABELS.get(scope, f"Scope {scope}"), 0.0) + kg
            )
            gases_by_scope.setdefault(scope, []).extend(e.gas for e in rows_for_activity)
            by_month[activity.period] = by_month.get(activity.period, 0.0) + kg
            gases_by_month.setdefault(activity.period, []).extend(e.gas for e in rows_for_activity)
            by_type[activity.activity_type] = by_type.get(activity.activity_type, 0.0) + kg
            gases_by_type.setdefault(activity.activity_type, []).extend(e.gas for e in rows_for_activity)
            rows.append(
                {
                    "activity_id": activity.id,
                    "document_id": activity.document_id,
                    "period": activity.period,
                    "activity_type": activity.activity_type,
                    "quantity": activity.quantity,
                    "unit": activity.unit,
                    "scope": scope,
                    "emissions_label": label_for_gases(e.gas for e in rows_for_activity),
                    "kg_co2e": kg,
                    "t_co2e": kg / 1000.0,
                    "factors": [
                        {
                            "factor_id": e.factor_code,
                            "source_url": factor_refs[e.factor_code].source_url if e.factor_code in factor_refs else None,
                            "source_organization": factor_refs[e.factor_code].source_organization if e.factor_code in factor_refs else None,
                            "db_factor_id": e.factor_id,
                            "gas": e.gas,
                            "kg_gas": e.kg_gas,
                            "factor_value": e.factor_value_used,
                            "factor_unit": e.factor_unit,
                            "kg_co2e": e.kg_co2e,
                        }
                        for e in rows_for_activity
                    ],
                    "formula": rows_for_activity[0].formula,
                    "calculated_at": rows_for_activity[0].calculated_at,
                }
            )
        else:
            preview = calculate(activity.activity_type, activity.quantity, activity.unit, activity.period)
            blocked.append(
                {
                    "activity_id": activity.id,
                    "period": activity.period,
                    "activity_type": activity.activity_type,
                    "quantity": activity.quantity,
                    "unit": activity.unit,
                    "reason": preview.block_reason,
                    "code": preview.block_code,
                }
            )

    total_kg = sum(totals_by_scope.values())
    by_scope_detail = [
        {
            "scope": scope,
            "scope_label": SCOPE_LABELS.get(scope, f"Scope {scope}"),
            "emissions_label": label_for_gases(gases_by_scope.get(scope, [])),
            "kg": totals_by_scope[SCOPE_LABELS.get(scope, f"Scope {scope}")],
            "t": totals_by_scope[SCOPE_LABELS.get(scope, f"Scope {scope}")] / 1000.0,
        }
        for scope in sorted(gases_by_scope)
    ]
    return {
        "business_id": business_id,
        "emissions_label": label_for_gases(e.gas for e in emissions) if emissions else "CO2e",
        "inventory_status": "partial_inventory",
        "total_kg_co2e": total_kg,
        "total_t_co2e": total_kg / 1000.0,
        "by_scope": totals_by_scope,
        "by_scope_labels": {entry["scope_label"]: entry["emissions_label"] for entry in by_scope_detail},
        "by_scope_detail": by_scope_detail,
        "by_month": [
            {
                "period": period,
                "kg_co2e": value,
                "t_co2e": value / 1000.0,
                "emissions_label": label_for_gases(gases_by_month.get(period, [])),
            }
            for period, value in sorted(by_month.items())
        ],
        "by_activity_type": [
            {
                "activity_type": key,
                "kg_co2e": value,
                "t_co2e": value / 1000.0,
                "emissions_label": label_for_gases(gases_by_type.get(key, [])),
            }
            for key, value in sorted(by_type.items(), key=lambda item: -item[1])
        ],
        "rows": rows,
        "blocked": blocked,
        "coverage": {
            "activities": len(activities),
            "calculated": len(rows),
            "blocked": len(blocked),
            "calculated_fraction": (len(rows) / len(activities)) if activities else None,
        },
    }
