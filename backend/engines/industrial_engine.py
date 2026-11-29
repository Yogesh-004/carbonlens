"""Industrial Intelligence.

The forecasting and anomaly-detection artifacts are produced by
``train_models.py`` from the real UCI Steel Industry Energy Consumption
dataset. Nothing is trained on synthetic data. Textile benchmarking is a
separate, cross-sectional comparison against published records.
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import MODEL_DIR, STEEL_DATASET_PATH
from ..models.database_models import Production
from . import data_registry as registry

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


def forecast_series(limit: int | None = None) -> dict:
    payload = _read_json(FORECAST_PATH)
    if payload is None:
        return {
            "available": False,
            "message": "Forecast artifact not found. Run: python train_models.py",
            "points": [],
        }
    points = payload.get("points", [])
    if limit:
        points = points[-limit:]
    return {**payload, "available": True, "points": points}


def anomaly_series(limit: int | None = None) -> dict:
    payload = _read_json(ANOMALY_PATH)
    if payload is None:
        return {
            "available": False,
            "message": "Anomaly artifact not found. Run: python train_models.py",
            "points": [],
            "top_anomalies": [],
        }
    points = payload.get("points", [])
    if limit:
        points = points[-limit:]
    def explain(point):
        return {**point, "reason": "Isolation Forest identified an unusual combination of observed energy features." if point.get('flagged') else "Not flagged by the saved anomaly model.",
                "suggested_investigation": "Compare shift schedule, production load, reactive power and meter records. This is not a confirmed fault or verified waste.",
                "expected_basis": "Forecast model estimate; not an equipment efficiency baseline."}
    return {**payload, "available": True, "points": points,
            "top_anomalies": [explain(p) for p in payload.get('top_anomalies', [])]}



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
                "note": "Cross-sectional factory observations; not a monthly time series and not a target.",
            }
            distribution_source = distribution["source"]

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
        }

    return {
        "process": process_key,
        "factory": {
            "electricity_kwh": electricity_kwh,
            "production_kg": production_kg,
            "specific_energy_consumption_kwh_per_kg": factory_sec,
        },
        "references": references,
        "distribution": distribution,
        "comparison": comparison,
        "available": bool(references or distribution),
        "message": None
        if references or distribution
        else "No published benchmark is registered for this process. Processes are not compared across each other.",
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
    usable = [
        row
        for row in rows
        if row.quantity and row.quantity > 0 and row.electricity_kwh is not None
    ]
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

    if len({row.unit.strip().lower() for row in usable}) != 1:
        return {'status':'incompatible_units','message':'Use one consistent production unit for baseline training.'}
    features = []
    target = []
    split = max(MIN_BASELINE_RECORDS - 2, int(len(usable) * 0.8))
    hours = [row.operating_hours for row in usable[:split] if row.operating_hours is not None]
    median_hours = statistics.median(hours) if hours else 0.0
    for row in usable:
        features.append([row.quantity, row.operating_hours if row.operating_hours is not None else median_hours])
        target.append(row.electricity_kwh)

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
        "note": "Trained only on this business's matched production and electricity records.",
    }
