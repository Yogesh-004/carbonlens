"""Central configuration for CarbonLens MSME.

All paths are resolved from the repository root so the application behaves the
same whether it is started from the root folder or from ``backend/``.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = Path(__file__).resolve().parent

load_dotenv(BACKEND_DIR / ".env")

DATABASE_URL = os.getenv(
    "DATABASE_URL", f"sqlite:///{(BACKEND_DIR / 'carbonlens.db').as_posix()}"
)
CORS_ORIGINS = [
    x.strip()
    for x in os.getenv(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if x.strip()
]

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()

# Data pack supplied with the project. The pack nests reference data in
# ``data/data``; the fallbacks keep the app usable if it is reorganised.
DATA_DIR = ROOT_DIR / "data" / "data"
if not DATA_DIR.exists():
    DATA_DIR = ROOT_DIR / "data"

REFERENCE_DIR = DATA_DIR / "reference"
REAL_REFERENCE_DIR = DATA_DIR / "real_reference"
TEMPLATE_DIR = DATA_DIR / "templates"

STEEL_DATASET_CANDIDATES = [
    DATA_DIR / "Steel_industry_data.csv",
    DATA_DIR / "real_training" / "industrial_energy" / "Steel_industry_data.csv",
    ROOT_DIR / "data" / "real_training" / "industrial_energy" / "Steel_industry_data.csv",
]
STEEL_DATASET_PATH = next((p for p in STEEL_DATASET_CANDIDATES if p.exists()), STEEL_DATASET_CANDIDATES[0])

MODEL_DIR = ROOT_DIR / "models"
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", str(BACKEND_DIR / "uploads"))).resolve()
DOCUMENT_PROVIDER = os.getenv("DOCUMENT_PROVIDER", "local")
DOCUMENT_ALLOW_EXTERNAL = os.getenv("DOCUMENT_ALLOW_EXTERNAL", "true").lower() == "true"
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
ALLOWED_UPLOAD_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
