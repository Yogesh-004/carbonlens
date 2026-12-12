import importlib.util
import logging
import os
import shutil
import sys
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from . import config
from .config import CORS_ORIGINS, GEMINI_API_KEY, GEMINI_MODEL
from .database import SessionLocal, engine, get_db
from .engines import industrial_engine
from .migrations import ensure_schema, startup_lock
from .models.database_models import Activity, Business, Document, Emission, EmissionFactor, User
from .routes import analytics, auth, businesses, documents, emissions, factors, finance, investments, passport, production, validation
from .seed import seed_factors
from .routes import workflow, journey
from .security import get_current_user

log = logging.getLogger("carbonlens")


@asynccontextmanager
async def lifespan(app):
    config.validate_production_config()
    # Serialize schema creation + factor seeding across processes. Without the
    # PostgreSQL advisory lock, two instances starting together can both pass
    # the check-then-create step and one crashes on duplicate objects.
    with startup_lock(engine):
        ensure_schema(engine)
        with SessionLocal() as db:
            seed_factors(db)
    yield


app = FastAPI(
    title="CarbonLens MSME",
    version="0.3.0",
    description="Carbon intelligence and green investment prototype for Indian manufacturing MSMEs.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    allow_credentials=True,
)


@app.middleware("http")
async def security_headers_and_limits(request: Request, call_next):
    limit = config.MAX_UPLOAD_BYTES + 2 * 1024 * 1024
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        return JSONResponse(status_code=413, content={"detail": {
            "code": "request_too_large", "message": "Request exceeds the maximum allowed size."}})
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    # The owner-checked original-document endpoint is framed by the app's own
    # preview iframe (cross-origin in dev: Vite :5173 -> API :8000), so it is
    # exempt from X-Frame-Options; ownership is enforced in the handler.
    if not (request.url.path.startswith("/api/documents/") and request.url.path.endswith("/original")):
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if config.IS_PRODUCTION:
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; connect-src 'self'; frame-ancestors 'self'",
        )
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    log.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": {
        "code": "internal_error", "message": "Internal server error."}})


# Auth router is public (register/login/logout/me); every other router is
# behind get_current_user, which enforces authentication only when
# CARBONLENS_REQUIRE_AUTH is enabled (production). Local/test mode keeps the
# pre-Phase-5 anonymous behaviour exactly.
app.include_router(auth.router)
for _router in (businesses.router, documents.router, factors.router, emissions.router,
                validation.router, production.router, analytics.router, investments.router,
                passport.router, finance.router, workflow.router, journey.router):
    app.include_router(_router, dependencies=[Depends(get_current_user)])


@app.get("/api/health", tags=["system"])
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        database_status = "connected"
    except Exception:
        database_status = "unavailable"
    ocr_available = bool(
        shutil.which("tesseract")
        or importlib.util.find_spec("paddleocr")
        or sys.platform == "win32"
    )
    model_status = industrial_engine.model_status()
    return {
        "status": "healthy" if database_status == "connected" else "degraded",
        "database": database_status,
        "phase": 2,
        "version": app.version,
        "environment": config.APP_ENV,
        "auth_required": config.REQUIRE_AUTH,
        "gemini_configured": bool(GEMINI_API_KEY),
        "gemini_model": GEMINI_MODEL if GEMINI_API_KEY else None,
        "models_available": model_status["available"],
        "models": {
            "steel_forecast_anomaly": model_status["available"],
            "domain": "steel",
            "textile_forecast": False,
        },
        "ocr_available": ocr_available,
        "document_provider": "tinyllama_with_validated_rules_fallback",
    }


@app.get("/api/overview", tags=["system"])
def overview(db: Session = Depends(get_db), user: User | None = Depends(get_current_user)):
    own_ids = None
    if user is not None:
        own_ids = [r[0] for r in db.execute(
            select(Business.id).where(Business.owner_user_id == user.id)).all()]
    emission_query = select(Emission)
    if own_ids is not None:
        emission_query = emission_query.join(Activity, Emission.activity_id == Activity.id).where(
            Activity.business_id.in_(own_ids))
    # Scoped aggregates over the caller's own emissions only.
    emission_rows = db.scalars(emission_query).all() if own_ids is not None else db.scalars(select(Emission)).all()
    emission_count = len(emission_rows)
    total_kg = sum(row.kg_co2e or 0.0 for row in emission_rows)
    non_co2_count = sum(1 for row in emission_rows if (row.gas or "").upper() != "CO2")
    emissions_label = None if not emission_count else ("CO2e" if non_co2_count else "CO2")

    def _scoped_count(model):
        query = select(func.count()).select_from(model)
        if user is not None:
            query = query.where(model.business_id.in_(own_ids)) if hasattr(model, "business_id") else query
        return db.scalar(query)

    return {
        "business_count": db.scalar(select(func.count()).select_from(Business).where(Business.owner_user_id == user.id)) if user is not None else db.scalar(select(func.count()).select_from(Business)),
        "document_count": _scoped_count(Document),
        "activity_count": _scoped_count(Activity),
        "factor_count": db.scalar(select(func.count()).select_from(EmissionFactor)),
        "emissions_tco2e": (float(total_kg) / 1000.0) if emission_count else None,
        "emissions_label": emissions_label,
        "emissions_unit": f"t {emissions_label}" if emissions_label else None,
        "models_available": industrial_engine.model_status()["available"],
        "status": "operational" if emission_count else "awaiting_calculated_activity",
    }


# Same-origin production serving: when enabled (default in production), the
# built frontend in frontend/dist is served by this app so session cookies
# are first-party. Mounted last so every /api route takes precedence.
_serve_frontend = os.getenv(
    "CARBONLENS_SERVE_FRONTEND", "true" if config.IS_PRODUCTION else "false"
).strip().lower() in {"1", "true", "yes", "on"}
if _serve_frontend and (config.FRONTEND_DIST / "index.html").exists():
    from fastapi.staticfiles import StaticFiles

    app.mount("/", StaticFiles(directory=str(config.FRONTEND_DIST), html=True), name="frontend")
