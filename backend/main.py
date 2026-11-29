from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .config import CORS_ORIGINS, GEMINI_API_KEY, GEMINI_MODEL
from .database import SessionLocal, engine, get_db
from .engines import industrial_engine
from .migrations import ensure_schema
from .models.database_models import Activity, Business, Document, Emission, EmissionFactor
from .routes import analytics, businesses, documents, emissions, factors, finance, investments, passport, production, validation
from .seed import seed_factors
from .routes import workflow, journey


@asynccontextmanager
async def lifespan(app):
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
)

app.include_router(businesses.router)
app.include_router(documents.router)
app.include_router(factors.router)
app.include_router(emissions.router)
app.include_router(validation.router)
app.include_router(production.router)
app.include_router(analytics.router)
app.include_router(investments.router)
app.include_router(passport.router)
app.include_router(finance.router)
app.include_router(workflow.router)
app.include_router(journey.router)


@app.get("/api/health", tags=["system"])
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {
        "status": "healthy",
        "database": "connected",
        "phase": 2,
        "version": app.version,
        "gemini_configured": bool(GEMINI_API_KEY),
        "gemini_model": GEMINI_MODEL if GEMINI_API_KEY else None,
        "models_available": industrial_engine.model_status()["available"],
        "document_provider": "tinyllama_with_validated_rules_fallback",
    }


@app.get("/api/overview", tags=["system"])
def overview(db: Session = Depends(get_db)):
    emission_count = db.scalar(select(func.count()).select_from(Emission))
    total_kg = db.scalar(select(func.coalesce(func.sum(Emission.kg_co2e), 0.0)))
    return {
        "business_count": db.scalar(select(func.count()).select_from(Business)),
        "document_count": db.scalar(select(func.count()).select_from(Document)),
        "activity_count": db.scalar(select(func.count()).select_from(Activity)),
        "factor_count": db.scalar(select(func.count()).select_from(EmissionFactor)),
        "emissions_tco2e": (float(total_kg) / 1000.0) if emission_count else None,
        "models_available": industrial_engine.model_status()["available"],
        "status": "operational" if emission_count else "awaiting_calculated_activity",
    }
