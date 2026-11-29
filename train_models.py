"""Train real industrial energy models on the UCI Steel Industry dataset.

Usage:
    python train_models.py

The script never creates synthetic training rows. It writes joblib artifacts
and JSON evaluation files consumed by the FastAPI backend.
"""
from __future__ import annotations

import json
import hashlib
import os
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("LOKY_MAX_CPU_COUNT", "4")

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, IsolationForest
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from backend.config import MODEL_DIR, STEEL_DATASET_PATH

RANDOM_STATE = 42
INTERVALS_PER_DAY = 96


def load_dataset(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise SystemExit(
            f"Steel dataset not found at {path}. Run data/download_uci.py or place "
            "Steel_industry_data.csv in data/data/."
        )
    frame = pd.read_csv(path)
    frame.columns = [c.strip() for c in frame.columns]
    frame["date"] = pd.to_datetime(frame["date"], format="%d/%m/%Y %H:%M", errors="coerce")
    frame = frame.dropna(subset=["date"]).sort_values("date")
    frame = frame.drop_duplicates(subset=["date"], keep="first").reset_index(drop=True)
    return frame


def build_features(frame: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    df = frame.copy()
    df["Usage_kWh"] = pd.to_numeric(df["Usage_kWh"], errors="coerce")
    df = df.dropna(subset=["Usage_kWh"]).reset_index(drop=True)

    for lag in (1, 2, 4, INTERVALS_PER_DAY):
        df[f"lag_{lag}"] = df["Usage_kWh"].shift(lag)

    shifted = df["Usage_kWh"].shift(1)
    df["rolling_mean_4"] = shifted.rolling(4).mean()
    df["rolling_mean_96"] = shifted.rolling(INTERVALS_PER_DAY).mean()
    df["rolling_std_96"] = shifted.rolling(INTERVALS_PER_DAY).std()

    reactive = pd.to_numeric(df["Lagging_Current_Reactive.Power_kVarh"], errors="coerce")
    df["reactive_lag_1"] = reactive.shift(1)
    df["reactive_lag_96"] = reactive.shift(INTERVALS_PER_DAY)

    df["hour"] = df["date"].dt.hour
    df["minute"] = df["date"].dt.minute
    df["day_of_week"] = df["date"].dt.dayofweek
    df["is_weekend"] = (df["day_of_week"] >= 5).astype(int)
    df["nsm"] = pd.to_numeric(df["NSM"], errors="coerce")
    # Current load category is not known before the target interval ends.
    df["load_type"] = df["Load_Type"].shift(1)

    load_dummies = pd.get_dummies(df["load_type"], prefix="load", dtype=float)
    df = pd.concat([df, load_dummies], axis=1)

    feature_names = [
        "lag_1",
        "lag_2",
        "lag_4",
        "lag_96",
        "rolling_mean_4",
        "rolling_mean_96",
        "rolling_std_96",
        "reactive_lag_1",
        "reactive_lag_96",
        "hour",
        "minute",
        "day_of_week",
        "is_weekend",
        "nsm",
    ] + list(load_dummies.columns)

    df = df.dropna(subset=feature_names).reset_index(drop=True)
    return df, feature_names


def metrics(actual, predicted) -> dict:
    return {
        "mae": float(mean_absolute_error(actual, predicted)),
        "rmse": float(mean_squared_error(actual, predicted) ** 0.5),
        "r2": float(r2_score(actual, predicted)),
        "records": int(len(actual)),
    }


def main() -> None:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    raw = load_dataset(STEEL_DATASET_PATH)
    df, feature_names = build_features(raw)

    X = df[feature_names].to_numpy(dtype=float)
    y = df["Usage_kWh"].to_numpy(dtype=float)

    n = len(df)
    train_end = int(n * 0.70)
    val_end = int(n * 0.85)

    X_train, y_train = X[:train_end], y[:train_end]
    X_val, y_val = X[train_end:val_end], y[train_end:val_end]
    X_test, y_test = X[val_end:], y[val_end:]

    ridge = Pipeline([("scale", StandardScaler()), ("model", Ridge(alpha=1.0))])
    ridge.fit(X_train, y_train)
    ridge_val = ridge.predict(X_val)
    ridge_test = ridge.predict(X_test)

    hgb = HistGradientBoostingRegressor(
        max_iter=300,
        learning_rate=0.06,
        max_depth=6,
        random_state=RANDOM_STATE,
    )
    hgb.fit(X_train, y_train)
    hgb_val = hgb.predict(X_val)
    hgb_test = hgb.predict(X_test)

    lag_index = feature_names.index("lag_1")
    naive_val = X_val[:, lag_index]
    naive_test = X_test[:, lag_index]

    validation = {
        "naive_persistence": metrics(y_val, naive_val),
        "ridge": metrics(y_val, ridge_val),
        "hist_gradient_boosting": metrics(y_val, hgb_val),
    }
    candidates = {"ridge": ridge, "hist_gradient_boosting": hgb}
    selected_name = min(
        ("ridge", "hist_gradient_boosting"), key=lambda name: validation[name]["mae"]
    )

    # Refit the selected model on train + validation, then evaluate once on test.
    X_fit = np.vstack([X_train, X_val])
    y_fit = np.concatenate([y_train, y_val])
    selected_model = candidates[selected_name]
    selected_model.fit(X_fit, y_fit)
    selected_test = selected_model.predict(X_test)

    test_metrics = {
        "naive_persistence": metrics(y_test, naive_test),
        "ridge": metrics(y_test, ridge_test),
        "hist_gradient_boosting": metrics(y_test, hgb_test),
        "selected_refit": metrics(y_test, selected_test),
    }

    improvement = None
    if test_metrics["naive_persistence"]["mae"]:
        improvement = (
            (test_metrics["naive_persistence"]["mae"] - test_metrics["selected_refit"]["mae"])
            / test_metrics["naive_persistence"]["mae"]
            * 100
        )

    joblib.dump(
        {
            "model": selected_model,
            "feature_names": feature_names,
            "target": "Usage_kWh",
            "selected_by": "validation_mae",
        },
        MODEL_DIR / "energy_forecast.joblib",
    )

    # Anomaly detection on the same leak-free feature matrix.
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train)
    detector = IsolationForest(
        n_estimators=200,
        contamination="auto",
        random_state=RANDOM_STATE,
        n_jobs=1,
    )
    detector.fit(X_train_scaled)
    scores = detector.score_samples(scaler.transform(X))
    flags = detector.predict(scaler.transform(X))
    joblib.dump(
        {
            "model": detector,
            "scaler": scaler,
            "feature_names": feature_names,
            "method": "IsolationForest",
        },
        MODEL_DIR / "anomaly_detector.joblib",
    )

    expected = selected_model.predict(X)
    timestamps = df["date"].dt.strftime("%Y-%m-%dT%H:%M:%S").tolist()

    forecast_points = [
        {
            "timestamp": timestamps[i],
            "actual": float(y[i]),
            "predicted": float(expected[i]),
            "naive": float(X[i, lag_index]),
        }
        for i in range(val_end, n)
    ]
    forecast_payload = {
        "domain": "steel",
        "dataset": "UCI Steel Industry Energy Consumption (dataset 851)",
        "split": "held-out test period",
        "test_start": timestamps[val_end],
        "test_end": timestamps[-1],
        "horizon": "one 15-minute interval ahead",
        "metrics": test_metrics["selected_refit"],
        "points": forecast_points[-288:],
        "chart_points_available": len(forecast_points),
    }
    (MODEL_DIR / "forecast_series.json").write_text(
        json.dumps(forecast_payload, indent=2), encoding="utf-8"
    )

    anomaly_points = [
        {
            "timestamp": timestamps[i],
            "actual": float(y[i]),
            "expected": float(expected[i]),
            "deviation": float(y[i] - expected[i]),
            "score": float(scores[i]),
            "flagged": bool(flags[i] == -1),
        }
        for i in range(val_end, n)
    ]
    top = sorted(
        [
            {
                "timestamp": timestamps[i],
                "actual": float(y[i]),
                "expected": float(expected[i]),
                "deviation": float(y[i] - expected[i]),
                "score": float(scores[i]),
            }
            for i in range(len(y))
            if flags[i] == -1
        ],
        key=lambda row: row["score"],
    )[:50]
    anomaly_payload = {
        "domain": "steel",
        "method": "IsolationForest",
        "contamination": "auto",
        "flagged_total": int((flags == -1).sum()),
        "total_records": int(n),
        "flagged_fraction": float((flags == -1).mean()),
        "points": anomaly_points[-288:],
        "top_anomalies": top,
        "note": "An anomaly is an unusual consumption pattern, not a confirmed equipment fault.",
    }
    (MODEL_DIR / "anomaly_series.json").write_text(
        json.dumps(anomaly_payload, indent=2), encoding="utf-8"
    )

    preprocessing = {
        "dataset": "UCI Steel Industry Energy Consumption",
        "timestamp_column": "date",
        "timestamp_format": "%d/%m/%Y %H:%M",
        "target": "Usage_kWh",
        "interval_minutes": 15,
        "lags": [1, 2, 4, 96],
        "rolling_windows": [4, 96],
        "features": feature_names,
        "split": {
            "train_fraction": 0.70,
            "validation_fraction": 0.15,
            "test_fraction": 0.15,
            "method": "chronological",
        },
        "leakage_controls": [
            "All lag and rolling features are shifted by at least one interval.",
            "Current-interval reactive power and power factor are excluded.",
            "No random shuffling of time-series rows.",
        ],
    }
    (MODEL_DIR / "preprocessing_config.json").write_text(
        json.dumps(preprocessing, indent=2), encoding="utf-8"
    )

    evaluation = {
        "validation": validation,
        "test": test_metrics,
        "selected_model": selected_name,
        "selection_rule": "lowest validation MAE",
        "selected_refit_test": test_metrics["selected_refit"],
        "improvement_vs_naive_mae_percent": improvement,
        "records": {
            "total": int(n),
            "train": int(len(y_train)),
            "validation": int(len(y_val)),
            "test": int(len(y_test)),
        },
        "dataset": {
            "path": str(STEEL_DATASET_PATH),
            "period_start": timestamps[0],
            "period_end": timestamps[-1],
            "raw_rows": int(len(raw)),
        },
    }
    (MODEL_DIR / "evaluation_metrics.json").write_text(
        json.dumps(evaluation, indent=2), encoding="utf-8"
    )

    metadata = {
        "forecast": {
            "algorithm": selected_name,
            "selected_by": "validation MAE",
            "target": "Usage_kWh",
            "horizon": "one 15-minute interval ahead",
            "features": feature_names,
            "training_period": {"start": timestamps[0], "end": timestamps[train_end - 1]},
            "validation_period": {"start": timestamps[train_end], "end": timestamps[val_end - 1]},
            "test_period": {"start": timestamps[val_end], "end": timestamps[-1]},
            "training_records": int(len(y_train)),
            "validation_records": int(len(y_val)),
            "test_records": int(len(y_test)),
            "metrics": test_metrics,
        },
        "anomaly": {
            "algorithm": "IsolationForest",
            "features": feature_names,
            "fit_records": int(len(y_train)),
            "flagged_total": int((flags == -1).sum()),
        },
        "source_dataset": {
            "sha256": hashlib.sha256(STEEL_DATASET_PATH.read_bytes()).hexdigest(),
            "name": "Steel Industry Energy Consumption",
            "provider": "UCI Machine Learning Repository (dataset 851)",
            "url": "https://archive.ics.uci.edu/dataset/851/steel%2Bindustry%2Benergy%2Bconsumption",
            "path": str(STEEL_DATASET_PATH),
        },
        "validated_domain": "steel",
        "known_limitations": [
            "Load category is lagged one interval; no current-interval load label is used.",
            "Trained on a single steel plant's 15-minute readings; results do not transfer to Indian textile MSMEs.",
            "One-interval-ahead forecasting only; longer horizons are not validated.",
            "No ground-truth anomaly labels exist, so no classification accuracy is reported.",
            "Anomalies are statistical deviations, not confirmed faults or energy waste.",
        ],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    (MODEL_DIR / "model_metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )

    print(json.dumps(evaluation["test"], indent=2))
    print(f"Selected model: {selected_name}")
    print(f"Artifacts written to {MODEL_DIR}")


if __name__ == "__main__":
    main()
