"""Idempotent loading of the supplied reference factors into SQLite."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .engines import data_registry as registry
from .models.database_models import EmissionFactor


def seed_factors(db: Session) -> dict:
    created = 0
    updated = 0
    for record in registry.load_factors():
        row = db.scalar(
            select(EmissionFactor).where(EmissionFactor.factor_id == record.factor_id)
        )
        if row is None:
            row = EmissionFactor(factor_id=record.factor_id)
            db.add(row)
            created += 1
        else:
            updated += 1
        row.activity_type = record.activity_type
        row.scope = record.scope
        row.factor_value = record.factor_value
        row.input_unit = record.input_unit
        row.output_unit = record.output_unit
        row.gas = record.gas
        row.geography = record.geography
        row.reporting_year = record.reporting_year
        row.source_organization = record.source_organization
        row.source_document = record.source_document
        row.source_url = record.source_url
        row.source_reference = record.source_reference
        row.version = record.version
        row.boundary = record.boundary
        row.verification_status = record.verification_status
        row.is_active = True
        row.last_updated = record.last_updated
    db.commit()
    return {"created": created, "updated": updated, "total": created + updated}
