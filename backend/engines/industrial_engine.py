"""Industrial Intelligence.

The forecasting and anomaly-detection artifacts are produced by
``train_models.py`` from the real UCI Steel Industry Energy Consumption
dataset. Nothing is trained on synthetic data. Textile benchmarking is a
separate, cross-sectional comparison against published records.
"""
from __future__ import annotations

import json
import math
import re
import statistics
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import MODEL_DIR, STEEL_DATASET_PATH
from ..models.database_models import Activity, Business, ExampleWorkspace, Production
from . import data_registry as registry
from .units import UnitConversionError, convert, dimension_of

METADATA_PATH = MODEL_DIR / "model_metadata.json"
METRICS_PATH = MODEL_DIR / "evaluation_metrics.json"
FORECAST_PATH = MODEL_DIR / "forecast_series.json"
ANOMALY_PATH = MODEL_DIR / "anomaly_series.json"
PREPROCESSING_PATH = MODEL_DIR / "preprocessing_config.json"
FORECAST_MODEL_PATH = MODEL_DIR / "energy_forecast.joblib"
ANOMALY_MODEL_PATH = MODEL_DIR / "anomaly_detector.joblib"


def _read_json(path: Path):
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def model_status() -> dict:
    metadata = _read_json(METADATA_PATH)
    metrics = _read_json(METRICS_PATH)
    artifacts = {
        "forecast_model": FORECAST_MODEL_PATH.exists(),
        "anomaly_model": ANOMALY_MODEL_PATH.exists(),
        "metadata": METADATA_PATH.exists(),
        "metrics": METRICS_PATH.exists(),
        "forecast_series": FORECAST_PATH.exists(),
        "anomaly_series": ANOMALY_PATH.exists(),
    }
    dataset_exists = STEEL_DATASET_PATH.exists()
    return {
        "available": bool(metadata and metrics and all(artifacts.values())),
        "artifacts": artifacts,
        "dataset": {
            "name": "Steel Industry Energy Consumption (UCI, dataset 851)",
            "path": str(STEEL_DATASET_PATH),
            "present": dataset_exists,
            "domain": "steel",
        },
        "metadata": metadata,
        "metrics": metrics,
        "message": None
        if metadata
        else "Models have not been trained yet. Run: python train_models.py",
    }


TEXTILE_PROCESSES = {
    "knitting", "dyeing", "weaving", "spinning", "printing",
    "garmenting", "compacting", "embroidery",
}

# Presentation bands for the saved IsolationForest score. The score is a
# negative decision value (lower = more unusual); it is NOT a probability
# and a band is NOT a fault diagnosis. Bands only order how strongly the
# statistical deviation should be investigated.
ANOMALY_SEVERITY_BANDS = [
    {"band": "high_statistical_deviation", "score_ceiling": -0.62,
     "description": "Score at or below -0.62: among the most unusual feature combinations in the artifact."},
    {"band": "elevated_statistical_deviation", "score_ceiling": -0.55,
     "description": "Score between -0.62 and -0.55: clearly unusual, below the typical flagged range."},
    {"band": "flagged_statistical_deviation", "score_ceiling": None,
     "description": "Flagged by the model (score above -0.55 and at/below the auto threshold): unusual, investigate if context suggests it matters."},
]

MIN_ANOMALY_RECORDS = 1000


def anomaly_severity_band(score) -> str:
    if score is None:
        return "unscored_statistical_deviation"
    if score <= -0.62:
        return "high_statistical_deviation"
    if score <= -0.55:
        return "elevated_statistical_deviation"
    return "flagged_statistical_deviation"


def _feature_consistency() -> dict:
    """Compare preprocessing_config features with the model metadata features.

    Inference (`tools/infer_steel.py`) rebuilds features with the shared
    `train_models.build_features` and selects columns by the artifact's
    stored `feature_names`, so both configs must agree in order.
    """
    preprocessing = _read_json(PREPROCESSING_PATH) or {}
    metadata = _read_json(METADATA_PATH) or {}
    configured = preprocessing.get("features")
    recorded = (metadata.get("forecast") or {}).get("features")
    if configured and recorded:
        status = "verified" if list(configured) == list(recorded) else "mismatch"
    else:
        status = "unavailable"
    return {
        "status": status,
        "feature_order_match": status == "verified",
        "features": recorded or configured or [],
        "feature_count": len(recorded or configured or []),
        "inference_method": "Shared train_models.build_features at inference; columns selected "
        "by the saved artifact feature_names order (no refit, no future values).",
        "leakage_controls": preprocessing.get("leakage_controls") or [
            "All lag and rolling features are shifted by at least one interval.",
            "Current-interval reactive power and power factor are excluded.",
            "No random shuffling of time-series rows.",
        ],
    }


def forecast_series(limit: int | None = None) -> dict:
    payload = _read_json(FORECAST_PATH)
    if payload is None:
        return {
            "available": False,
            "status": "insufficient_data",
            "forecast_type": "held_out_test_replay",
            "training_industry": "steel",
            "message": "Forecast artifact not found. Run: python train_models.py",
            "points": [],
        }
    points = payload.get("points", [])
    if limit:
        points = points[-limit:]
    metadata = _read_json(METADATA_PATH) or {}
    return {
        **payload,
        "available": True,
        "status": "available",
        "forecast_type": "held_out_test_replay",
        "forecast_type_explanation": (
            "These points replay the saved model's one-step-ahead predictions on the "
            "held-out steel test period (2018). They are historical evaluation points, "
            "not a forecast for any business and not future consumption."
        ),
        "training_industry": "steel",
        "prediction_horizon": payload.get("horizon"),
        "feature_consistency": _feature_consistency(),
        "metrics_interpretation": {
            "mae": "Mean absolute error: the average absolute difference between the "
            "one-interval-ahead prediction and the observed kWh on the held-out test period.",
            "rmse": "Root mean squared error: like MAE but large errors count more; "
            "it is always at least the MAE when errors vary.",
            "r2": "R-squared on the held-out test period (steel domain only).",
        },
        "limitations": metadata.get("known_limitations") or [
            "Trained on a single steel plant's 15-minute readings; results do not transfer to Indian textile MSMEs.",
            "One-interval-ahead forecasting only; longer horizons are not validated.",
        ],
        "points": points,
    }


def _explain_anomaly(point: dict, payload: dict) -> dict:
    actual = point.get("actual")
    expected = point.get("expected")
    deviation = point.get("deviation")
    if deviation is None and actual is not None and expected is not None:
        deviation = actual - expected
    deviation_percent = None
    if deviation is not None and expected not in (None, 0):
        deviation_percent = deviation / expected * 100
    score = point.get("score")
    band = anomaly_severity_band(score)
    context = {
        "artifact_records": payload.get("total_records"),
        "flagged_total": payload.get("flagged_total"),
        "flagged_fraction": payload.get("flagged_fraction"),
        "domain": payload.get("domain") or "steel",
    }
    return {
        **point,
        "period": (point.get("timestamp") or "")[:7] or None,
        "reporting_period": (point.get("timestamp") or "")[:7] or None,
        "deviation_kwh": deviation,
        "deviation_percent_vs_expected": deviation_percent,
        "severity_band": band,
        "score_interpretation": (
            "IsolationForest score (negative decision value): lower means more unusual. "
            "It is not a probability and not a fault severity."
        ),
        "what_happened": (
            f"Observed consumption was {actual} kWh for this 15-minute steel interval vs a "
            f"forecast-model estimate of {expected} kWh (deviation {deviation} kWh"
            + (f", {deviation_percent:+.1f}% vs estimate" if deviation_percent is not None else "")
            + "). The deviation combines both consumption and model error; it is not by itself waste."
        ),
        "how_unusual": (
            f"IsolationForest score {score} places this interval in band '{band}' "
            f"({payload.get('flagged_total')} of {payload.get('total_records')} artifact intervals were flagged)."
        ),
        "evidence_summary": context,
        "hypotheses": [
            "HYPOTHESIS (unverified): production load, product mix or operating regime differed from typical intervals.",
            "HYPOTHESIS (unverified): shift schedule, standby/idle operation or auxiliary loads changed.",
            "HYPOTHESIS (unverified): metering or data-quality issue in the interval.",
        ],
        "investigation_steps": [
            "Compare the interval with shift/production logs for the same timestamp.",
            "Check metered totals and reactive-power records around the interval.",
            "Look for repeated intervals in the same operating regime before concluding anything.",
            "Record findings as evidence before assigning any fault or waste cause.",
        ],
        "reason": "Isolation Forest identified an unusual combination of observed energy features.",
        "suggested_investigation": "Compare shift schedule, production load, reactive power and meter records. This is not a confirmed fault or verified waste.",
        "expected_basis": "Forecast model estimate for the interval; not an equipment efficiency baseline and not measured expected consumption.",
    }


def anomaly_series(limit: int | None = None) -> dict:
    payload = _read_json(ANOMALY_PATH)
    if payload is None or (payload.get("total_records") or 0) < MIN_ANOMALY_RECORDS:
        return {
            "available": False,
            "status": "insufficient_data",
            "message": (
                "Anomaly artifact is unavailable or below the minimum-data gate "
                f"({MIN_ANOMALY_RECORDS} records). No anomaly explanation is produced from insufficient data."
            ),
            "points": [],
            "top_anomalies": [],
        }
    points = payload.get("points", [])
    if limit:
        points = points[-limit:]
    return {
        **payload,
        "available": True,
        "status": "available",
        "points": points,
        "top_anomalies": [_explain_anomaly(p, payload) for p in payload.get('top_anomalies', [])],
        "score_interpretation": (
            "Scores are IsolationForest negative decision values (lower = more unusual). "
            "They are not probabilities, recall/precision, or fault severities."
        ),
        "severity_thresholds": ANOMALY_SEVERITY_BANDS,
        "minimum_data": {
            "required_records": MIN_ANOMALY_RECORDS,
            "artifact_records": payload.get("total_records"),
            "met": True,
        },
        "accuracy_note": (
            "No labelled anomaly ground truth exists for this artifact, so precision, "
            "recall and anomaly accuracy are not claimed."
        ),
        "training_industry": "steel",
    }



def _benchmark_rows(process: str) -> list[dict]:
    process_key = (process or "").strip().lower().replace(" ", "_")
    rows = []
    for row in registry.load_benchmarks():
        if (row.get("process") or "").strip().lower().replace(" ", "_") == process_key:
            value = row.get("value")
            try:
                value = float(value)
            except (TypeError, ValueError):
                continue
            rows.append({**row, "value": value})
    return rows


def benchmark(process: str, electricity_kwh: float | None, production_kg: float | None) -> dict:
    process_key = (process or "").strip().lower().replace(" ", "_")
    references = _benchmark_rows(process_key)
    factory_sec = None
    if electricity_kwh is not None and production_kg:
        factory_sec = float(electricity_kwh) / float(production_kg)

    distribution = None
    distribution_source = None
    if process_key == "dyeing":
        values = []
        for row in registry.load_textile_dyeing():
            try:
                values.append(float(row["energy_intensity_kwh_per_kg"]))
            except (KeyError, TypeError, ValueError):
                continue
        if values:
            distribution = {
                "count": len(values),
                "mean": statistics.fmean(values),
                "median": statistics.median(values),
                "min": min(values),
                "max": max(values),
                "p25": statistics.quantiles(values, n=4)[0] if len(values) >= 4 else None,
                "p75": statistics.quantiles(values, n=4)[2] if len(values) >= 4 else None,
                "unit": "kWh/kg",
                "source": "textile_dyeing_2019.csv (MDPI, Table 1)",
                "source_url": "https://www.mdpi.com/2673-7248/2/4/29",
                "reference_period": "2019 annual",
                "geography": "Bangladesh",
                "benchmark_type": "external_published_reference",
                "is_regulatory_limit": False,
                "note": "Cross-sectional factory observations; not a monthly time series and not a target.",
            }
            distribution_source = distribution["source"]

    enriched_references = [
        {
            **row,
            "benchmark_type": "external_published_reference",
            "is_regulatory_limit": False,
            "benchmark_kind": "external",
            "comparable_processes": [process_key],
            "applicability": (
                "External published reference for the same process only. It is not a "
                "regulatory limit, not a target, and not comparable across processes "
                "or product mixes without boundary justification."
            ),
        }
        for row in references
    ]

    comparison = None
    if factory_sec is not None and references:
        reference = references[0]
        comparison = {
            "factory_sec_kwh_per_kg": factory_sec,
            "reference_value": reference["value"],
            "difference": factory_sec - reference["value"],
            "difference_percent": ((factory_sec - reference["value"]) / reference["value"] * 100)
            if reference["value"]
            else None,
            "reference_period": reference.get("reference_period"),
            "geography": reference.get("geography"),
            "verification_status": reference.get("verification_status"),
            "notes": reference.get("notes"),
            "source_url": reference.get("source_url"),
            "source_table": reference.get("source_table"),
            "benchmark_type": "external_published_reference",
            "is_regulatory_limit": False,
            "comparable": True,
            "comparison_basis": "Same-process published reference value vs the supplied single-period business SEC.",
            "applicability": (
                "Same process only; check product mix, boundary (which operations are "
                "inside the metered energy) and reference period before interpreting the gap."
            ),
        }
    elif factory_sec is not None and distribution:
        comparison = {
            "factory_sec_kwh_per_kg": factory_sec,
            "reference_value": distribution["median"],
            "reference_label": "median of published dyeing factories",
            "difference": factory_sec - distribution["median"],
            "difference_percent": ((factory_sec - distribution["median"]) / distribution["median"] * 100)
            if distribution["median"]
            else None,
            "reference_period": "2019 annual",
            "geography": "Bangladesh",
            "verification_status": "transcribed_public_reference",
            "notes": "Compare only with the same process and product mix.",
            "source_url": distribution.get("source_url"),
            "benchmark_type": "external_published_reference",
            "is_regulatory_limit": False,
            "comparable": True,
            "comparison_basis": "Median of published same-process (dyeing) factory intensities vs the supplied single-period business SEC.",
            "applicability": (
                "Cross-sectional annual factories in Bangladesh (2019), dyeing only. "
                "Not a regulatory limit and not a monthly target for an Indian MSME."
            ),
        }

    return {
        "process": process_key,
        "benchmark_type": "external_published_reference",
        "is_regulatory_limit": False,
        "factory": {
            "electricity_kwh": electricity_kwh,
            "production_kg": production_kg,
            "specific_energy_consumption_kwh_per_kg": factory_sec,
            "value_kind": "single_period_user_supplied" if factory_sec is not None else "unavailable",
        },
        "own_historical_baseline": {
            "available": False,
            "note": (
                "This endpoint compares one supplied period against an external reference. "
                "The business's own historical baseline (median of its matched monthly "
                "intensities, minimum 3 paired periods) is reported by "
                "GET /api/businesses/{id}/energy-intensity and /data-readiness."
            ),
        },
        "references": enriched_references,
        "distribution": distribution,
        "comparison": comparison,
        "available": bool(references or distribution),
        "message": None
        if references or distribution
        else "No published benchmark is registered for this process. Processes are not compared across each other.",
    }


# ---------------------------------------------------------------------------
# Energy intensity + textile data readiness (Phase 2)
#
# Electricity intensity only: confirmed grid-electricity activities (converted
# to kWh) divided by same-period Production. Fuel energy is never converted
# or mixed into this intensity. Every result is `derived` from confirmed
# records, never `measured`, and unavailable values stay null with reasons.
# ---------------------------------------------------------------------------

_PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_PRODUCTION_CANONICAL = {"mass": ("kg", "kg"), "volume": ("litre", "l"), "count": ("unit", "unit")}
FUEL_ACTIVITY_TYPES = {"diesel", "lpg", "petrol", "natural_gas"}


def normalize_production_quantity(quantity, unit):
    """(normalized_value, canonical_unit, dimension) or None if not verified.

    Mass normalizes to kg (tonne/mt/t convert at 1000 kg), volume to litre,
    counts to unit. Dimensions without a verified production meaning
    (energy, distance) return None so callers mark the period unavailable
    instead of guessing.
    """
    try:
        dimension = dimension_of(unit or "")
        if dimension is None or dimension not in _PRODUCTION_CANONICAL:
            return None
        if quantity is None or not math.isfinite(float(quantity)):
            return None
        label, target = _PRODUCTION_CANONICAL[dimension]
        return convert(float(quantity), unit, target).value, label, dimension
    except (TypeError, ValueError, UnitConversionError):
        return None


def _confirmed_electricity_by_period(db: Session, business_id: int) -> dict:
    """period -> {kwh, activity_ids, invalid_activity_ids} for confirmed grid activities."""
    periods: dict[str, dict] = {}
    rows = db.scalars(
        select(Activity)
        .where(
            Activity.business_id == business_id,
            Activity.activity_type == "grid_electricity",
            Activity.confirmed == True,  # noqa: E712 - SQLAlchemy comparison
        )
        .order_by(Activity.period, Activity.id)
    ).all()
    for activity in rows:
        slot = periods.setdefault(activity.period, {"kwh": 0.0, "activity_ids": [], "invalid_activity_ids": []})
        try:
            slot["kwh"] += convert(activity.quantity, activity.unit, "kWh").value
            slot["activity_ids"].append(activity.id)
        except (TypeError, ValueError, UnitConversionError):
            slot["invalid_activity_ids"].append(activity.id)
    return periods


def _month_index(period: str) -> int | None:
    if not period or not _PERIOD_RE.match(str(period)):
        return None
    year, month = str(period)[:4], int(str(period)[5:7])
    return int(year) * 12 + (month - 1)


def _month_from_index(index: int) -> str:
    year, month = divmod(index, 12)
    return f"{year:04d}-{month + 1:02d}"


def _monthly_intensity_entries(db: Session, business_id: int) -> tuple[list[dict], dict]:
    electricity = _confirmed_electricity_by_period(db, business_id)
    production_rows = db.scalars(
        select(Production).where(Production.business_id == business_id).order_by(Production.period, Production.id)
    ).all()
    production_by_period: dict[str, list] = {}
    for row in production_rows:
        production_by_period.setdefault(row.period, []).append(row)
    fuel_periods = sorted({
        row.period
        for row in db.scalars(
            select(Activity).where(
                Activity.business_id == business_id,
                Activity.activity_type.in_(sorted(FUEL_ACTIVITY_TYPES)),
                Activity.confirmed == True,  # noqa: E712
            )
        ).all()
    })

    entries: list[dict] = []
    for period in sorted(set(electricity) | set(production_by_period)):
        reasons: list[dict] = []
        energy = electricity.get(period)
        energy_kwh = None
        activity_ids: list[int] = []
        if energy is None:
            reasons.append({"code": "energy_missing",
                            "message": "No confirmed grid-electricity activity for this period; intensity cannot be calculated."})
        else:
            activity_ids = list(energy["activity_ids"])
            if energy["invalid_activity_ids"]:
                reasons.append({"code": "energy_unit_invalid",
                                "message": "A confirmed electricity activity uses a unit that cannot be converted to kWh; it is excluded and the period is incomplete."})
            elif energy["activity_ids"]:
                energy_kwh = energy["kwh"]

        rows = production_by_period.get(period) or []
        production_row = rows[0] if len(rows) == 1 else None
        normalized = None
        intensity_value = None
        intensity_unit = None
        if not rows:
            reasons.append({"code": "production_missing",
                            "message": "No production record for this period; periods are never matched across months."})
        elif len(rows) > 1:
            reasons.append({"code": "duplicate_production_records",
                            "message": "Multiple production records exist for this period; none is chosen automatically."})
        elif rows[0].quantity is None or not math.isfinite(float(rows[0].quantity)):
            reasons.append({"code": "production_invalid", "message": "Production quantity is missing or not numeric."})
        elif float(rows[0].quantity) == 0:
            reasons.append({"code": "production_zero", "message": "Production quantity is zero; dividing by zero would fabricate an intensity."})
        elif float(rows[0].quantity) < 0:
            reasons.append({"code": "production_invalid", "message": "Production quantity is negative."})
        else:
            normalized = normalize_production_quantity(rows[0].quantity, rows[0].unit)
            if normalized is None:
                reasons.append({"code": "invalid_production_unit",
                                "message": f"Production unit '{rows[0].unit}' has no verified conversion for intensity; use kg, tonne, litre or unit."})

        if _month_index(period) is None:
            reasons.append({"code": "invalid_period", "message": f"Period '{period}' is not YYYY-MM."})

        if not reasons and energy_kwh is not None and normalized is not None:
            intensity_value = energy_kwh / normalized[0]
            intensity_unit = f"kWh/{normalized[1]}"

        entries.append({
            "period": period,
            "status": "calculated" if intensity_value is not None else "incomplete",
            "measurement_type": "derived" if intensity_value is not None else None,
            "basis": "Confirmed grid electricity (kWh) / same-period production quantity" if intensity_value is not None else None,
            "energy_kwh": energy_kwh,
            "electricity_source_activity_ids": activity_ids,
            "production_quantity": production_row.quantity if production_row else None,
            "production_unit": production_row.unit if production_row else None,
            "production_normalized_quantity": normalized[0] if normalized else None,
            "production_normalized_unit": normalized[1] if normalized else None,
            "production_record_id": production_row.id if production_row else None,
            "operating_hours_recorded": production_row.operating_hours if production_row else None,
            "intensity_value": intensity_value,
            "intensity_unit": intensity_unit,
            "fuel_energy_included": False,
            "reasons": reasons,
        })
    summary = {
        "energy_periods": len(electricity),
        "production_periods": len(production_by_period),
        "union_periods": len(entries),
        "paired_periods": sum(1 for e in entries if e["intensity_value"] is not None),
        "incomplete_periods": sum(1 for e in entries if e["intensity_value"] is None),
        "energy_only_periods": sorted(set(electricity) - set(production_by_period)),
        "production_only_periods": sorted(set(production_by_period) - set(electricity)),
        "fuel_periods_excluded_from_intensity": fuel_periods,
    }
    return entries, summary


def own_baseline(calculated_entries: list[dict]) -> dict:
    """Business's OWN historical baseline: median of its matched monthly intensities."""
    units = {e["production_normalized_unit"] for e in calculated_entries if e.get("production_normalized_unit")}
    if len(calculated_entries) < 3:
        return {"available": False, "minimum_paired_periods": 3,
                "paired_periods": len(calculated_entries),
                "reason": "Fewer than 3 period-matched calculated intensities; a median baseline is not presented from insufficient data."}
    if len(units) != 1:
        return {"available": False, "minimum_paired_periods": 3,
                "paired_periods": len(calculated_entries),
                "reason": "Calculated periods use mixed normalized production units; intensities are not comparable as one baseline."}
    values = [e["intensity_value"] for e in calculated_entries]
    unit = calculated_entries[0]["intensity_unit"]
    return {
        "available": True,
        "median_intensity": statistics.median(values),
        "intensity_unit": unit,
        "paired_periods": len(calculated_entries),
        "basis": "Median of this business's own period-matched electricity intensities (derived). "
        "This is an internal baseline, not an external industry benchmark.",
    }


def energy_intensity(db: Session, business_id: int, granularity: str = "monthly") -> dict:
    business = db.get(Business, business_id)
    monthly, summary = _monthly_intensity_entries(db, business_id)
    calculated = [e for e in monthly if e["intensity_value"] is not None]
    result: dict = {
        "business_id": business_id,
        "industry": business.sector if business else None,
        "manufacturing_process": business.manufacturing_process if business else None,
        "business_production_unit": business.production_unit if business else None,
        "granularity": granularity,
        "energy_basis": "electricity_only",
        "fuel_energy_included": False,
        "fuel_note": "Fuel consumption is not converted to kWh here; mixing fuel into electricity intensity would require a verified conversion that is not applied.",
        "measurement_type": "derived_from_confirmed_records",
        "summary": summary,
        "own_historical_baseline": own_baseline(calculated),
        "note": "Unavailable intensity is null with reasons; missing data is never shown as zero and periods are matched only within the same YYYY-MM.",
    }
    if granularity == "yearly":
        by_year: dict[str, list[dict]] = {}
        for entry in monthly:
            if _month_index(entry["period"]) is not None:
                by_year.setdefault(entry["period"][:4], []).append(entry)
        yearly = []
        for year in sorted(by_year):
            rows = by_year[year]
            calc = [e for e in rows if e["intensity_value"] is not None]
            incomplete = [e for e in rows if e["intensity_value"] is None]
            units = {e["production_normalized_unit"] for e in calc}
            reasons = []
            value = None
            unit_label = None
            energy_total = sum(e["energy_kwh"] for e in calc) if calc else None
            production_total = None
            if len(units) > 1:
                reasons.append({"code": "mixed_production_units",
                                "message": "Year contains mixed normalized production units; annual intensity is not calculated."})
            elif calc:
                production_total = sum(e["production_normalized_quantity"] for e in calc)
                if production_total and production_total > 0:
                    value = energy_total / production_total
                    unit_label = f"kWh/{calc[0]['production_normalized_unit']}"
            if not calc:
                reasons.append({"code": "no_calculated_months",
                                "message": "No month in this year has both confirmed energy and valid same-period production."})
            yearly.append({
                "period": year,
                "year": int(year),
                "status": "calculated" if value is not None else "incomplete",
                "measurement_type": "derived" if value is not None else None,
                "energy_kwh": energy_total,
                "production_normalized_quantity": production_total,
                "production_normalized_unit": calc[0]["production_normalized_unit"] if len(units) == 1 else None,
                "intensity_value": value,
                "intensity_unit": unit_label,
                "calculated_months": [e["period"] for e in calc],
                "incomplete_months": [
                    {"period": e["period"], "reason_codes": [r["code"] for r in e["reasons"]]} for e in incomplete
                ],
                "electricity_source_activity_ids": [i for e in calc for i in e["electricity_source_activity_ids"]],
                "production_record_ids": [e["production_record_id"] for e in calc if e["production_record_id"] is not None],
                "reasons": reasons,
            })
        result["periods"] = yearly
        result["monthly_detail"] = monthly
    else:
        result["periods"] = monthly
    return result


def data_readiness(db: Session, business_id: int) -> dict:
    """Textile/general data-readiness report. No model is trained by this call."""
    business = db.get(Business, business_id)
    monthly, summary = _monthly_intensity_entries(db, business_id)
    calculated = [e for e in monthly if e["intensity_value"] is not None]
    valid_periods = sorted(p for p in {e["period"] for e in monthly} if _month_index(p) is not None)
    missing_months: list[str] = []
    if valid_periods:
        start, end = _month_index(valid_periods[0]), _month_index(valid_periods[-1])
        present = {_month_index(p) for p in valid_periods}
        missing_months = [_month_from_index(i) for i in range(start, end + 1) if i not in present]
    sector = (business.sector if business else "") or ""
    process = ((business.manufacturing_process if business else "") or "").strip().lower()
    process = process.replace(" ", "_")
    is_textile = "textile" in sector.lower() or process in TEXTILE_PROCESSES
    is_example = bool(db.scalar(select(ExampleWorkspace.id).where(ExampleWorkspace.business_id == business_id)))
    units = {e["production_normalized_unit"] for e in calculated}
    sufficient = (
        not is_example
        and len(calculated) >= MIN_BASELINE_RECORDS
        and len(units) == 1
    )
    next_required: list[str] = []
    if is_example:
        next_required.append("Example workspaces cannot train models; use real business records.")
    if len(calculated) < MIN_BASELINE_RECORDS:
        next_required.append(
            f"Add {MIN_BASELINE_RECORDS - len(calculated)} more period-aligned month(s) with both confirmed electricity and production "
            f"(currently {len(calculated)} paired of {MIN_BASELINE_RECORDS} required by the baseline gate)."
        )
    if summary["energy_only_periods"]:
        next_required.append(f"Add production records for electricity periods: {', '.join(summary['energy_only_periods'])}.")
    if summary["production_only_periods"]:
        next_required.append(f"Add/confirm electricity records for production periods: {', '.join(summary['production_only_periods'])}.")
    if missing_months:
        next_required.append(f"Record energy and production for missing months in the observed span: {', '.join(missing_months)}.")
    if len(units) > 1:
        next_required.append("Use one consistent production dimension/unit across periods (mixed normalized units block a single baseline).")
    incomplete_codes = sorted({r["code"] for e in monthly for r in e["reasons"]})
    return {
        "business_id": business_id,
        "industry": sector or None,
        "manufacturing_process": (business.manufacturing_process if business else None),
        "is_textile_industry": is_textile,
        "production_unit": business.production_unit if business else None,
        "example_workspace": is_example,
        "coverage": {
            **summary,
            "span_first_period": valid_periods[0] if valid_periods else None,
            "span_last_period": valid_periods[-1] if valid_periods else None,
            "missing_months_in_span": missing_months,
            "paired_fraction_of_union": (
                summary["paired_periods"] / summary["union_periods"] if summary["union_periods"] else None
            ),
            "operating_hours_recorded_periods": sum(
                1 for e in calculated if e.get("operating_hours_recorded") is not None
            ),
            "operating_days_source": "unavailable — no persisted operating-days record; operating hours are as recorded on Production rows",
        },
        "paired_periods": [e["period"] for e in calculated],
        "incomplete_reasons": incomplete_codes,
        "own_historical_baseline": own_baseline(calculated),
        "baseline_readiness": {
            "status": "example_training_prohibited" if is_example else ("sufficient_for_training_plan" if sufficient else "insufficient_data"),
            "required_paired_periods": MIN_BASELINE_RECORDS,
            "paired_periods_available": len(calculated),
            "single_normalized_production_unit": len(units) == 1,
            "note": "Project gate for proposing a baseline training/validation plan. It is not a claim that a textile forecast model already exists.",
        },
        "training_plan": (
            {
                "status": "ready_to_propose",
                "steps": [
                    "Freeze the paired confirmed dataset version and record its source period range.",
                    "Use a chronological train/test split (no shuffling); report MAE/RMSE/R² on held-out months only.",
                    "Prefer a simple production-adjusted baseline first; compare against naive persistence.",
                    "Do not replace the steel artifacts; save any business model under its own name with its own evaluation.",
                ],
            }
            if sufficient
            else {
                "status": "insufficient_data",
                "reason": "Training is not proposed until the paired-period gate is met with real, consistent records.",
            }
        ),
        "business_forecast": {
            "available": False,
            "status": "insufficient_data",
            "reason": "No textile/monthly business forecast model is trained. The steel artifact forecasts one 15-minute interval in the steel domain and is never applied to this business's monthly records.",
        },
        "next_required_data": next_required,
        "note": "Readiness uses confirmed business records only. No values are invented for missing periods.",
    }


MIN_BASELINE_RECORDS = 12


def train_baseline(db: Session, business_id: int) -> dict:
    from ..models.database_models import ExampleWorkspace
    if db.scalar(select(ExampleWorkspace.id).where(ExampleWorkspace.business_id==business_id)):
        return {'status':'example_training_prohibited','message':'Example inputs must never train industrial models.'}
    rows = db.scalars(
        select(Production)
        .where(Production.business_id == business_id)
        .order_by(Production.period)
    ).all()
    # Energy may come from the Production row itself (legacy/manual entry) or
    # from confirmed grid-electricity activities for the same period. Both are
    # real recorded sources; nothing is inferred for unmatched periods.
    activity_energy = _confirmed_electricity_by_period(db, business_id)
    usable = []
    for row in rows:
        if not row.quantity or row.quantity <= 0:
            continue
        electricity = row.electricity_kwh
        if electricity is None:
            slot = activity_energy.get(row.period) or {}
            if slot.get("activity_ids") and not slot.get("invalid_activity_ids"):
                electricity = slot["kwh"]
        if electricity is not None:
            usable.append((row, float(electricity)))
    if len(usable) < MIN_BASELINE_RECORDS:
        return {
            "status": "insufficient_data",
            "message": "Insufficient real production and energy records.",
            "records_available": len(usable),
            "records_required": MIN_BASELINE_RECORDS,
        }

    try:
        import joblib
        import numpy as np
        from sklearn.linear_model import Ridge
        from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
    except Exception as exc:  # pragma: no cover
        return {"status": "dependency_missing", "message": str(exc)}

    normalized_rows = []
    for row, _electricity in usable:
        normalized = normalize_production_quantity(row.quantity, row.unit)
        if normalized is None:
            return {'status': 'incompatible_units',
                    'message': 'Production unit has no verified normalization for baseline training.'}
        normalized_rows.append(normalized)
    if len({item[2] for item in normalized_rows}) != 1:
        return {'status':'incompatible_units','message':'Use one consistent production unit (or verified equivalents) for baseline training.'}
    features = []
    target = []
    split = max(MIN_BASELINE_RECORDS - 2, int(len(usable) * 0.8))
    hours = [row.operating_hours for row, _e in usable[:split] if row.operating_hours is not None]
    median_hours = statistics.median(hours) if hours else 0.0
    for (row, electricity), (quantity, _unit, _dim) in zip(usable, normalized_rows):
        features.append([quantity, row.operating_hours if row.operating_hours is not None else median_hours])
        target.append(electricity)

    X = np.asarray(features, dtype=float)
    y = np.asarray(target, dtype=float)
    split = max(MIN_BASELINE_RECORDS - 2, int(len(X) * 0.8))
    X_train, X_test = X[:split], X[split:]
    y_train, y_test = y[:split], y[split:]

    model = Ridge(alpha=1.0)
    model.fit(X_train, y_train)
    predictions = model.predict(X_test)
    metrics = {
        "mae": float(mean_absolute_error(y_test, predictions)),
        "rmse": float(mean_squared_error(y_test, predictions) ** 0.5),
        "r2": float(r2_score(y_test, predictions)) if len(y_test) >= 2 else None,
        "train_records": int(len(X_train)),
        "test_records": int(len(X_test)),
    }

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    artifact = MODEL_DIR / f"baseline_business_{business_id}.joblib"
    joblib.dump(
        {
            "model": model,
            "features": ["production_quantity", "operating_hours"],
            "median_operating_hours": median_hours,
            "business_id": business_id,
        },
        artifact,
    )
    return {
        "status": "trained",
        "algorithm": "Ridge regression",
        "artifact": str(artifact),
        "features": ["production_quantity", "operating_hours"],
        "records": len(usable),
        "metrics": metrics,
        "energy_source": "Production.electricity_kwh where recorded, otherwise confirmed grid-electricity activities for the same period.",
        "note": "Trained only on this business's matched production and electricity records.",
    }
