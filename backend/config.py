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

# --- Phase 5: authentication / production mode ---------------------------
# Local development and the automated test suite run with auth DISABLED
# (anonymous local mode, exactly the pre-Phase-5 behaviour). Production
# deployment MUST set APP_ENV=production (auth then defaults ON) or
# CARBONLENS_REQUIRE_AUTH=true explicitly. Startup validation in
# backend.main refuses to boot a misconfigured production instance.
APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
IS_PRODUCTION = APP_ENV == "production"
REQUIRE_AUTH = os.getenv(
    "CARBONLENS_REQUIRE_AUTH", "true" if IS_PRODUCTION else "false"
).strip().lower() in {"1", "true", "yes", "on"}
SESSION_TTL_DAYS = int(os.getenv("CARBONLENS_SESSION_TTL_DAYS", "7"))
SESSION_COOKIE_NAME = os.getenv("CARBONLENS_SESSION_COOKIE", "cl_session")
COOKIE_SECURE = os.getenv(
    "CARBONLENS_COOKIE_SECURE", "true" if IS_PRODUCTION else "false"
).strip().lower() in {"1", "true", "yes", "on"}
COOKIE_SAMESITE = os.getenv("CARBONLENS_COOKIE_SAMESITE", "lax").strip().lower()
# One-time code an operator distributes to claim a pre-auth (legacy/demo)
# business for a specific new account. Empty = claiming disabled (default).
CLAIM_CODE = os.getenv("CARBONLENS_CLAIM_CODE", "").strip()
AUTH_RATE_LIMIT_ATTEMPTS = int(os.getenv("CARBONLENS_AUTH_RATE_ATTEMPTS", "10"))
AUTH_RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("CARBONLENS_AUTH_RATE_WINDOW", "300"))
# Directory the production server can serve the built frontend from
# (same-origin deployment keeps session cookies first-party).
FRONTEND_DIST = Path(os.getenv("FRONTEND_DIST", str(ROOT_DIR / "frontend" / "dist")))

# --- Object storage (Phase 5G): local filesystem (default) or Supabase S3 ----
STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "local").strip().lower()
SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_S3_ACCESS_KEY = os.getenv("SUPABASE_S3_ACCESS_KEY", "").strip()
SUPABASE_S3_SECRET_KEY = os.getenv("SUPABASE_S3_SECRET_KEY", "").strip()
SUPABASE_STORAGE_BUCKET = os.getenv("SUPABASE_STORAGE_BUCKET", "documents").strip() or "documents"
SUPABASE_S3_REGION = os.getenv("SUPABASE_S3_REGION", "us-east-1").strip() or "us-east-1"
SUPABASE_SIGNED_URL_TTL_SECONDS = int(os.getenv("SUPABASE_SIGNED_URL_TTL_SECONDS", "300"))


def validate_production_config() -> list[str]:
    """Fail fast on unsafe production configuration. Returns warnings."""
    problems: list[str] = []
    if IS_PRODUCTION:
        if not REQUIRE_AUTH:
            problems.append("CARBONLENS_REQUIRE_AUTH must be true in production.")
        if not COOKIE_SECURE:
            problems.append("CARBONLENS_COOKIE_SECURE must be true in production (HTTPS).")
        if "*" in CORS_ORIGINS:
            problems.append("CORS_ORIGINS must not contain '*' in production.")
        if SESSION_TTL_DAYS <= 0 or SESSION_TTL_DAYS > 30:
            problems.append("CARBONLENS_SESSION_TTL_DAYS should be between 1 and 30.")
        if STORAGE_BACKEND == "supabase":
            missing = [name for name, value in (
                ("SUPABASE_URL", SUPABASE_URL),
                ("SUPABASE_S3_ACCESS_KEY", SUPABASE_S3_ACCESS_KEY),
                ("SUPABASE_S3_SECRET_KEY", SUPABASE_S3_SECRET_KEY),
            ) if not value]
            if missing:
                problems.append("Supabase storage selected but missing env: " + ", ".join(missing) + ".")
            if not 0 < SUPABASE_SIGNED_URL_TTL_SECONDS <= 604800:
                problems.append(
                    "SUPABASE_SIGNED_URL_TTL_SECONDS must be between 1 and 604800 (SigV4 limit)."
                )
    if problems:
        raise RuntimeError("Unsafe production configuration: " + " ".join(problems))
    return problems
