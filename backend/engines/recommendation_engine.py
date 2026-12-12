"""Applicability-based recommendation engine.

Savings are only computed when the user supplies the engineering inputs that
the published action template requires. Otherwise the action is returned with
``insufficient_information`` and a list of missing inputs. No default savings
percentages are invented.
"""
from __future__ import annotations

from . import data_registry as registry
import math

EQUIPMENT_MAP = {
    "LED": {"lighting", "light", "lamps", "led"},
    "MOTOR": {"motor", "motors", "pump", "fan", "blower"},
    "COMP": {"compressor", "compressors", "air_compressor"},
    "VFD": {"motor", "pump", "fan", "blower", "compressor", "vfd"},
    "SOLAR": {"rooftop", "roof", "solar", "site"},
    "PF": {"distribution", "electrical", "panel", "transformer", "power_factor"},
    "HEAT": {"boiler", "stenter", "dryer", "thermic_fluid", "process_heat"},
    "MAINT": {"motor", "pump", "compressor", "boiler", "machine", "general"},
}

REQUIRED_INPUTS = {
    "LED": ["quantity", "old_w", "new_w"],
    "MOTOR": ["shaft_kw", "old_efficiency", "new_efficiency"],
    "COMP": ["before_kw", "after_kw"],
    "VFD": ["before_kw", "after_kw"],
    "SOLAR": ["self_consumed_kwh"],
    "PF": ["power_factor_penalty_inr_per_year"],
    "HEAT": ["displaced_fuel_energy_kwh"],
    "MAINT": ["before_kw", "after_kw"],
}


def _num(specs: dict, key: str) -> float | None:
    value = specs.get(key)
    if value is None or value == "":
        return None
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _estimate(action_id: str, specs: dict, hours: float | None, tariff: float | None, capex: float | None) -> tuple[dict | None, list[str]]:
    required = REQUIRED_INPUTS.get(action_id, [])
    missing = [key for key in required if _num(specs, key) is None]
    if action_id in {"LED", "MOTOR", "COMP", "VFD", "MAINT"} and hours is None and _num(specs, "annual_hours") is None:
        missing.append("annual_hours")
    if missing:
        return None, missing

    if any(_num(specs, key) < 0 for key in required):
        return None, ["engineering_inputs_must_be_nonnegative"]
    if action_id == "MOTOR" and not all(0 < _num(specs, key) <= 1 for key in ("old_efficiency", "new_efficiency")):
        return None, ["motor_efficiencies_must_be_fractions_between_0_and_1"]
    if action_id == "HEAT":
        return None, ["fuel_specific_conversion_and_verified_recovery_efficiency_required"]

    annual_hours = _num(specs, "annual_hours") if _num(specs, "annual_hours") is not None else hours
    if annual_hours is not None and not 0 <= annual_hours <= 8760:
        return None, ["annual_hours_must_be_between_0_and_8760"]
    savings_kwh = None
    basis = None

    if action_id == "LED":
        savings_kwh = _num(specs, "quantity") * (_num(specs, "old_w") - _num(specs, "new_w")) * annual_hours / 1000
        basis = "quantity x (old_w - new_w) x annual_hours / 1000"
    elif action_id == "MOTOR":
        savings_kwh = (
            _num(specs, "shaft_kw")
            * (1 / _num(specs, "old_efficiency") - 1 / _num(specs, "new_efficiency"))
            * annual_hours
        )
        basis = "shaft_kw x (1/old_efficiency - 1/new_efficiency) x annual_hours"
    elif action_id in {"COMP", "VFD", "MAINT"}:
        savings_kwh = (_num(specs, "before_kw") - _num(specs, "after_kw")) * annual_hours
        basis = "(before_kw - after_kw) x annual_hours"
    elif action_id == "SOLAR":
        savings_kwh = _num(specs, "self_consumed_kwh")
        basis = "self_consumed_kwh"
    elif action_id == "PF":
        savings_kwh = 0.0
        basis = "Power-factor correction does not reduce kWh by itself; only documented penalty savings are counted."

    if savings_kwh is not None and savings_kwh < 0:
        return None, ["savings_negative_check_inputs"]

    annual_savings_inr = savings_kwh * tariff if (savings_kwh is not None and tariff is not None) else None
    if action_id == "PF":
        annual_savings_inr = _num(specs, "power_factor_penalty_inr_per_year")

    payback_years = None
    if capex and annual_savings_inr and annual_savings_inr > 0:
        payback_years = capex / annual_savings_inr

    return {
        "annual_energy_savings_kwh": savings_kwh,
        "annual_savings_inr": annual_savings_inr,
        "capex_inr": capex,
        "simple_payback_years": payback_years,
        "calculation_basis": basis,
        "tariff_inr_per_kwh": tariff,
        "annual_hours": annual_hours,
    }, []


def _payload_annual_hours(payload, specs: dict) -> float | None:
    """Explicit annual hours: direct annual, else per-day x days, else spec.

    The deprecated ambiguous ``operating_hours`` field is intentionally not
    read here; the API schema rejects it so 8 h/day can never be silently
    treated as 8 h/year.
    """
    annual = getattr(payload, "annual_operating_hours", None)
    if annual is not None:
        return float(annual)
    per_day = getattr(payload, "operating_hours_per_day", None)
    days = getattr(payload, "operating_days_per_year", None)
    if per_day is not None and days is not None:
        return float(per_day) * float(days)
    return _num(specs, "annual_hours")


def recommend(payload, input_provenance: dict | None = None) -> dict:
    specs = payload.existing_specs or {}
    equipment = (payload.equipment_type or "").strip().lower().replace(" ", "_")
    capex = _num(specs, "investment_cost_inr")
    tariff = payload.electricity_tariff_inr_per_kwh
    if tariff is None:
        tariff = _num(specs, "tariff_inr_per_kwh")
    annual_hours = _payload_annual_hours(payload, specs)

    results = []
    for action in registry.load_actions():
        action_id = action.get("action_id")
        applicable_equipment = EQUIPMENT_MAP.get(action_id, set())
        if equipment and applicable_equipment and equipment not in applicable_equipment:
            results.append(
                {
                    "action_id": action_id,
                    "name": action.get("name"),
                    "applicability": "not_applicable",
                    "reason": f"Registered for {sorted(applicable_equipment)}, not for '{equipment}'.",
                    "estimate": None,
                    "required_inputs": REQUIRED_INPUTS.get(action_id, []),
                    "source_url": action.get("source_url"),
                    "source_status": action.get("source_status"),
                }
            )
            continue

        estimate, missing = _estimate(action_id, specs, annual_hours, tariff, capex)
        if not equipment:
            estimate, missing = None, ['equipment_type']
        if estimate:
            estimate['evidence_quality'] = 'engineering_estimate_from_user_inputs'
            estimate['industry_process_status'] = 'Technical review required; published action is not proof of applicability to this process.'
            if input_provenance is not None:
                estimate['input_provenance'] = input_provenance
        results.append(
            {
                "action_id": action_id,
                "name": action.get("name"),
                "applicability": "insufficient_information" if estimate is None else "applicable",
                "reason": None
                if estimate
                else "Provide the missing engineering inputs; no default savings are assumed.",
                "missing_inputs": missing,
                "required_inputs": REQUIRED_INPUTS.get(action_id, []),
                "estimate": estimate,
                "notes": action.get("notes"),
                "source_url": action.get("source_url"),
                "source_status": action.get("source_status"),
                "technical_review_required": action.get("technical_review_required", True),
            }
        )

    applicable = [r for r in results if r["applicability"] == "applicable"]
    return {
        "industry": payload.industry,
        "process": payload.process,
        "equipment_type": payload.equipment_type,
        "budget_inr": payload.budget_inr,
        "results": results,
        "summary": {
            "applicable": len(applicable),
            "insufficient_information": sum(
                1 for r in results if r["applicability"] == "insufficient_information"
            ),
            "not_applicable": sum(1 for r in results if r["applicability"] == "not_applicable"),
            "estimated_annual_savings_inr": applicable[0]["estimate"]["annual_savings_inr"] if len(applicable) == 1 else None,
            "aggregation_note": "Alternative actions may overlap. Savings are not added until interactions have been reviewed in investment optimization.",
        },
        "disclaimer": "Engineering templates from the published action library. Savings are "
        "user-specific estimates, not verified outcomes, and require a technical review.",
    }
