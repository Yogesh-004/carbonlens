from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..engines import data_registry as registry
from ..engines import industrial_engine
from ..models.database_models import Business, User
from ..security import assert_business_access, get_current_user

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/model-status")
def model_status():
    return industrial_engine.model_status()


@router.get("/forecast")
def forecast(limit: int = Query(default=288, ge=24, le=2000)):
    return industrial_engine.forecast_series(limit=limit)


@router.get("/anomalies")
def anomalies(limit: int = Query(default=288, ge=24, le=2000)):
    return industrial_engine.anomaly_series(limit=limit)


@router.get("/benchmark")
def benchmark(
    process: str = Query(..., description="knitting, dyeing, weaving, spinning ..."),
    electricity_kwh: float | None = Query(default=None, ge=0),
    production_kg: float | None = Query(default=None, gt=0),
):
    return industrial_engine.benchmark(process, electricity_kwh, production_kg)


@router.get("/textile-reference")
def textile_reference():
    rows = registry.load_textile_dyeing()
    values = []
    for row in rows:
        try:
            values.append(float(row["energy_intensity_kwh_per_kg"]))
        except (KeyError, TypeError, ValueError):
            continue
    return {
        "source": "MDPI (2022), Table 1 — annual Bangladesh dyeing factories",
        "source_url": "https://www.mdpi.com/2673-7248/2/4/29",
        "process": "dyeing",
        "records": rows,
        "count": len(rows),
        "note": "Cross-sectional annual observations. Not a monthly time series; not used for forecasting.",
        "values": values,
    }


@router.get("/datasets")
def datasets():
    return {
        "reference": registry.dataset_manifest(),
        "steel": {
            "path": str(industrial_engine.STEEL_DATASET_PATH),
            "present": industrial_engine.STEEL_DATASET_PATH.exists(),
            "permitted_use": "steel-domain forecasting and anomaly detection only",
        },
        "textile": {
            "records": len(registry.load_textile_dyeing()),
            "permitted_use": "benchmarking and exploratory comparison only",
        },
        "templates": {
            name: {"rows": len(rows), "status": "empty_template" if not rows else "template_with_rows"}
            for name, rows in registry.load_templates().items()
        },
        "unavailable": [
            "Verified Indian textile monthly paired energy/production series",
            "Verified material and freight emission factors",
            "Verified litre-based fuel density",
            "Real MSME bills (must be supplied with consent)",
        ],
    }


@router.post("/baseline")
def train_baseline(business_id: int, db: Session = Depends(get_db), user: User | None = Depends(get_current_user)):
    assert_business_access(db, user, business_id)
    return industrial_engine.train_baseline(db, business_id)

@router.get('/steel-inference')
def steel_inference(index: int = Query(default=0, ge=0, le=5241)):
    import subprocess, sys, os, json, importlib.util
    from pathlib import Path
    root=Path(__file__).resolve().parents[2]
    if importlib.util.find_spec('sklearn'):
        command=[sys.executable,'-m','tools.infer_steel',str(index)]
    else:
        runtime=Path(os.getenv('CARBONLENS_ML_PYTHON','C:/Program Files/PostgreSQL/18/pgAdmin 4/python/python.exe'))
        if not runtime.exists(): raise HTTPException(503,'Saved models require the compatible scikit-learn runtime. Configure CARBONLENS_ML_PYTHON.')
        command=[str(runtime),str(root/'tools/local_runtime.py'),'tools.infer_steel',str(index)]
    try:
        result=subprocess.run(command,cwd=root,capture_output=True,text=True,timeout=60,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode: raise ValueError('Inference runtime failed')
        return json.loads(result.stdout)
    except Exception:
        raise HTTPException(503,'Saved-model inference is unavailable. Check model artifacts and compatible Python/scikit-learn runtime.')
