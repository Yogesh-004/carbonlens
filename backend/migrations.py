"""Safe, additive SQLite schema management.

``Base.metadata.create_all`` only creates missing tables; it never adds columns
to a table that already exists and it cannot relax a NOT NULL constraint. This
module fills that gap for databases created by Phase 1:

1. New columns are added with ``ALTER TABLE ... ADD COLUMN`` (nullable).
2. A table is rebuilt only when an existing column must become nullable. Rows
   are copied across by column name; nothing is deleted before the copy.
"""
from __future__ import annotations

import logging
from contextlib import contextmanager

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.schema import MetaData

from .database import Base

log = logging.getLogger("carbonlens.migrations")

# Fixed key for the PostgreSQL session-level advisory lock that serializes
# schema creation/seeding when more than one process starts at the same time
# (for example a rolling redeploy). The value is arbitrary but must be stable
# across every CarbonLens instance sharing a database.
STARTUP_LOCK_KEY = 0x434C3642  # "CL6B"


@contextmanager
def startup_lock(engine: Engine):
    """Serialize schema/seed startup across processes on PostgreSQL.

    ``Base.metadata.create_all`` performs a check-then-create, which two
    concurrent processes can lose: both see a missing table and one fails with
    a duplicate-object error. PostgreSQL session advisory locks are released
    automatically if the process dies, so they are safe for container
    restarts. SQLite is a single-process local default and needs no lock.
    """
    if engine.dialect.name != "postgresql":
        yield
        return

    connection = engine.connect()
    try:
        connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": STARTUP_LOCK_KEY})
        # End the transaction while keeping the session-level lock held.
        connection.commit()
        yield
    finally:
        try:
            connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": STARTUP_LOCK_KEY})
            connection.commit()
        except Exception:
            # Never return a connection that may still hold the lock to the pool.
            connection.invalidate()
        finally:
            connection.close()

# column -> table pairs that must be nullable in the Phase 2 schema
NULLABLE_REQUIREMENTS = {
    "activities": ["document_id"],
    "emission_factors": ["kg_co2e_per_unit"],
}


def _rebuild_table(engine: Engine, table) -> None:
    """Rebuild ``table`` with the current model definition, preserving rows.

    SQLite-only: the rebuild uses PRAGMA commands. On PostgreSQL the
    NOT-NULL relaxation path is not applicable (fresh schemas are created
    by create_all), so callers must skip rebuilds on other dialects."""
    if engine.dialect.name != "sqlite":
        raise RuntimeError("Table rebuild migration is only supported on SQLite; "
                           "on PostgreSQL create the schema fresh or migrate with ALTER TABLE.")
    tmp_name = f"{table.name}__migrating"
    tmp = table.to_metadata(MetaData(), name=tmp_name)
    with engine.begin() as conn:
        conn.execute(text("PRAGMA foreign_keys=OFF"))
        existing = {
            row[1] for row in conn.execute(text(f'PRAGMA table_info("{table.name}")'))
        }
        tmp.create(conn)
        common = [c.name for c in table.columns if c.name in existing]
        if common:
            cols = ", ".join(f'"{c}"' for c in common)
            conn.execute(
                text(
                    f'INSERT INTO "{tmp_name}" ({cols}) '
                    f'SELECT {cols} FROM "{table.name}"'
                )
            )
        conn.execute(text(f'DROP TABLE "{table.name}"'))
        conn.execute(text(f'ALTER TABLE "{tmp_name}" RENAME TO "{table.name}"'))
        conn.execute(text("PRAGMA foreign_keys=ON"))
    log.info("Rebuilt table %s preserving %d columns", table.name, len(common))


def _needs_rebuild(inspector, table_name: str, required: list[str]) -> bool:
    columns = {c["name"]: c for c in inspector.get_columns(table_name)}
    for name in required:
        col = columns.get(name)
        if col is not None and not col.get("nullable", True):
            return True
    return False


def ensure_schema(engine: Engine) -> list[str]:
    """Create/upgrade the schema. Returns a list of human-readable actions."""
    actions: list[str] = []
    inspector = inspect(engine)

    for table_name, required in NULLABLE_REQUIREMENTS.items():
        if inspector.has_table(table_name) and _needs_rebuild(
            inspector, table_name, required
        ):
            if engine.dialect.name != "sqlite":
                log.warning("Skipping SQLite table rebuild for %s on %s; "
                            "relax the constraint with a dialect-specific ALTER TABLE if required.",
                            table_name, engine.dialect.name)
                actions.append(f"skipped_rebuild_non_sqlite {table_name}")
                continue
            table = Base.metadata.tables[table_name]
            _rebuild_table(engine, table)
            actions.append(f"rebuilt {table_name} to relax NOT NULL constraints")
            inspector = inspect(engine)

    before = set(inspector.get_table_names())
    Base.metadata.create_all(engine)
    inspector = inspect(engine)
    after = set(inspector.get_table_names())
    for created in sorted(after - before):
        actions.append(f"created table {created}")

    for table in Base.metadata.sorted_tables:
        if not inspector.has_table(table.name):
            continue
        existing = {c["name"] for c in inspector.get_columns(table.name)}
        for column in table.columns:
            if column.name in existing:
                continue
            type_sql = column.type.compile(engine.dialect)
            ddl = f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {type_sql}'
            with engine.begin() as conn:
                conn.execute(text(ddl))
            actions.append(f"added column {table.name}.{column.name}")

    if actions:
        log.info("Schema actions: %s", "; ".join(actions))
    return actions
