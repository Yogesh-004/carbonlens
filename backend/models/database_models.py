"""SQLAlchemy models.

Phase 1 tables are kept and extended with nullable columns only. New tables are
purely additive. ``backend.migrations.ensure_schema`` upgrades an existing
Phase 1 SQLite file without dropping user rows.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    """Registered account owner (Phase 5). Passwords are only ever stored as
    PBKDF2-HMAC-SHA256 hashes; session tokens are stored hashed (see
    backend/security.py). Legacy businesses have owner_user_id NULL until an
    operator-issued claim code links them to an account."""
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(300))
    is_demo: Mapped[bool | None] = mapped_column(Boolean, default=False, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime, default=_utcnow, nullable=True)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime, default=_utcnow, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Business(Base):
    __tablename__ = "businesses"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(200))
    sector: Mapped[str] = mapped_column(String(100))
    location: Mapped[str] = mapped_column(String(200))
    manufacturing_process: Mapped[str | None] = mapped_column(String(120), nullable=True)
    production_unit: Mapped[str | None] = mapped_column(String(30), nullable=True)
    msme_registration: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime, default=_utcnow, nullable=True)


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("business_id", "sha256"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"))
    filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(30), default="pending")
    stored_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    document_type: Mapped[str | None] = mapped_column(String(80), nullable=True)
    document_number: Mapped[str | None] = mapped_column(String(120), nullable=True)
    supplier_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    invoice_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    total_amount_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    extraction_source: Mapped[str | None] = mapped_column(String(30), nullable=True)
    extraction_model: Mapped[str | None] = mapped_column(String(80), nullable=True)
    raw_extraction: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    confirmed_values: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    extraction_warnings: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime, default=_utcnow, nullable=True)


class DocumentLineItem(Base):
    __tablename__ = "document_line_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    line_number: Mapped[int] = mapped_column(default=1)
    description: Mapped[str | None] = mapped_column(String(300), nullable=True)
    activity_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str | None] = mapped_column(String(30), nullable=True)
    amount_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    fuel_type: Mapped[str | None] = mapped_column(String(60), nullable=True)
    material_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    extra: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class Activity(Base):
    __tablename__ = "activities"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"), nullable=True)
    business_id: Mapped[int | None] = mapped_column(ForeignKey("businesses.id"), nullable=True)
    activity_type: Mapped[str] = mapped_column(String(100))
    period: Mapped[str] = mapped_column(String(7))
    quantity: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(30))
    amount_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    usage_purpose: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    validation_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    validation_notes: Mapped[list | None] = mapped_column(JSON, nullable=True)
    confirmed: Mapped[bool | None] = mapped_column(Boolean, default=False, nullable=True)
    original_quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    original_unit: Mapped[str | None] = mapped_column(String(30), nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime, default=_utcnow, nullable=True)


class EmissionFactor(Base):
    __tablename__ = "emission_factors"
    id: Mapped[int] = mapped_column(primary_key=True)
    factor_id: Mapped[str | None] = mapped_column(String(120), unique=True, nullable=True)
    activity_type: Mapped[str] = mapped_column(String(100))
    scope: Mapped[int | None] = mapped_column(nullable=True)
    factor_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    input_unit: Mapped[str | None] = mapped_column(String(30), nullable=True)
    output_unit: Mapped[str | None] = mapped_column(String(30), nullable=True)
    gas: Mapped[str | None] = mapped_column(String(20), nullable=True)
    geography: Mapped[str | None] = mapped_column(String(120), nullable=True)
    reporting_year: Mapped[str | None] = mapped_column(String(40), nullable=True)
    source_organization: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_document: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_reference: Mapped[str | None] = mapped_column(String(200), nullable=True)
    version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    boundary: Mapped[str | None] = mapped_column(Text, nullable=True)
    verification_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    is_active: Mapped[bool | None] = mapped_column(Boolean, default=True, nullable=True)
    last_updated: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Legacy Phase 1 column kept nullable so an old database can be upgraded.
    kg_co2e_per_unit: Mapped[float | None] = mapped_column(Float, nullable=True)


class Emission(Base):
    __tablename__ = "emissions"
    id: Mapped[int] = mapped_column(primary_key=True)
    activity_id: Mapped[int] = mapped_column(ForeignKey("activities.id"))
    factor_id: Mapped[int | None] = mapped_column(ForeignKey("emission_factors.id"), nullable=True)
    scope: Mapped[int] = mapped_column()
    kg_co2e: Mapped[float] = mapped_column(Float)
    gas: Mapped[str | None] = mapped_column(String(20), nullable=True)
    kg_gas: Mapped[float | None] = mapped_column(Float, nullable=True)
    factor_value_used: Mapped[float | None] = mapped_column(Float, nullable=True)
    factor_unit: Mapped[str | None] = mapped_column(String(30), nullable=True)
    factor_code: Mapped[str | None] = mapped_column(String(120), nullable=True)
    factor_version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    formula: Mapped[str | None] = mapped_column(Text, nullable=True)
    gwp_set: Mapped[str | None] = mapped_column(String(60), nullable=True)
    calculated_at: Mapped[datetime | None] = mapped_column(DateTime, default=_utcnow, nullable=True)


class Production(Base):
    __tablename__ = "production"
    __table_args__ = (UniqueConstraint("business_id", "period"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"))
    period: Mapped[str] = mapped_column(String(7))
    quantity: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(30))
    operating_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    electricity_kwh: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime, default=_utcnow, nullable=True)


class Equipment(Base):
    __tablename__ = "equipment"
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"))
    equipment_type: Mapped[str] = mapped_column(String(120))
    quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    rated_power_kw: Mapped[float | None] = mapped_column(Float, nullable=True)
    operating_hours_per_day: Mapped[float | None] = mapped_column(Float, nullable=True)
    age_years: Mapped[float | None] = mapped_column(Float, nullable=True)


class InvestmentPlan(Base):
    __tablename__ = "investment_plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int | None] = mapped_column(ForeignKey("businesses.id"), nullable=True)
    objective: Mapped[str] = mapped_column(String(40))
    budget_inr: Mapped[float] = mapped_column(Float)
    request_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    result_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime, default=_utcnow, nullable=True)


class Passport(Base):
    __tablename__ = "passports"
    id: Mapped[int] = mapped_column(primary_key=True)
    passport_id: Mapped[str] = mapped_column(String(40), unique=True)
    business_id: Mapped[int | None] = mapped_column(ForeignKey("businesses.id"), nullable=True)
    payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime, default=_utcnow, nullable=True)

class CalculationHistory(Base):
    """Append-only snapshots; live emissions remain one calculation per activity."""
    __tablename__ = "calculation_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    activity_id: Mapped[int] = mapped_column(ForeignKey("activities.id"))
    business_id: Mapped[int | None] = mapped_column(ForeignKey("businesses.id"), nullable=True)
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

class Recommendation(Base):
    __tablename__ = 'recommendations'
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey('businesses.id'))
    kind: Mapped[str] = mapped_column(String(80))
    payload: Mapped[dict] = mapped_column(JSON)
    input_hash: Mapped[str] = mapped_column(String(64))
    selected: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

class Implementation(Base):
    __tablename__ = 'implementations'
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey('businesses.id'))
    plan_id: Mapped[int] = mapped_column(ForeignKey('investment_plans.id'))
    status: Mapped[str] = mapped_column(String(50), default='planned')
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

class FinanceAssessment(Base):
    __tablename__ = 'finance_assessments'
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey('businesses.id'))
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

class ExampleWorkspace(Base):
    __tablename__ = 'example_workspaces'
    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey('businesses.id'), unique=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
