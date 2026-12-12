"""Read-only access to the supplied reference data pack.

Nothing here is generated at runtime. Values come from the CSV/JSON files in
``data/data`` and every record keeps its source URL and table reference.
"""
from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from ..config import REAL_REFERENCE_DIR, REFERENCE_DIR, TEMPLATE_DIR

MISSING = {"", "na", "n/a", "none", "null", "nan", "-"}


def factor_is_available(factor_value, verification_status) -> bool:
    """Single availability rule shared by registry, API and calculations.

    A factor is usable only when it has a numeric value and is not marked
    unavailable in the reference pack.
    """
    return factor_value is not None and (verification_status or "").strip().lower() != "unavailable"


def _clean(value):
    if value is None:
        return None
    value = str(value).strip()
    return None if value.lower() in MISSING else value


def _number(value):
    value = _clean(value)
    if value is None:
        return None
    try:
        return float(value)
    except ValueError:
        return None


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = []
        for row in csv.DictReader(handle):
            rows.append({(k or "").strip(): _clean(v) for k, v in row.items()})
        return rows


@dataclass(frozen=True)
class FactorRecord:
    factor_id: str
    activity_type: str
    scope: int | None
    factor_value: float | None
    input_unit: str | None
    output_unit: str | None
    gas: str | None
    geography: str | None
    reporting_year: str | None
    source_organization: str | None
    source_document: str | None
    source_url: str | None
    source_reference: str | None
    version: str | None
    boundary: str | None
    verification_status: str | None
    last_updated: str | None
    available: bool = field(default=True)

    @property
    def is_available(self) -> bool:
        return factor_is_available(self.factor_value, self.verification_status)


def _as_factor(row: dict) -> FactorRecord:
    scope = _number(row.get("applicable_scope"))
    return FactorRecord(
        factor_id=row.get("factor_id") or "",
        activity_type=(row.get("activity_type") or "").strip(),
        scope=int(scope) if scope is not None else None,
        factor_value=_number(row.get("factor_value")),
        input_unit=row.get("input_unit"),
        output_unit=row.get("output_unit"),
        gas=row.get("gas"),
        geography=row.get("geography"),
        reporting_year=row.get("reporting_year"),
        source_organization=row.get("source_organization"),
        source_document=row.get("source_document"),
        source_url=row.get("source_url"),
        source_reference=row.get("source_page_or_table"),
        version=row.get("version"),
        boundary=row.get("calculation_boundary"),
        verification_status=row.get("verification_status"),
        last_updated=row.get("last_updated"),
        available=factor_is_available(_number(row.get("factor_value")), row.get("verification_status")),
    )


@lru_cache(maxsize=1)
def load_factors() -> tuple[FactorRecord, ...]:
    path = REFERENCE_DIR / "emission_factors.csv"
    rows = read_csv(path)
    if not rows:
        return tuple()
    return tuple(_as_factor(row) for row in rows if row.get("factor_id"))


@lru_cache(maxsize=1)
def factors_by_activity() -> dict[str, list[FactorRecord]]:
    grouped: dict[str, list[FactorRecord]] = {}
    for factor in load_factors():
        grouped.setdefault(factor.activity_type, []).append(factor)
    return grouped


@lru_cache(maxsize=1)
def load_benchmarks() -> tuple[dict, ...]:
    return tuple(read_csv(REFERENCE_DIR / "sector_benchmarks.csv"))


@lru_cache(maxsize=1)
def load_textile_dyeing() -> tuple[dict, ...]:
    return tuple(read_csv(REAL_REFERENCE_DIR / "textile_dyeing_2019.csv"))


@lru_cache(maxsize=1)
def load_interventions() -> tuple[dict, ...]:
    return tuple(read_csv(REAL_REFERENCE_DIR / "industrial_interventions.csv"))


@lru_cache(maxsize=1)
def load_before_after() -> tuple[dict, ...]:
    return tuple(read_csv(REAL_REFERENCE_DIR / "before_after_case.csv"))


@lru_cache(maxsize=1)
def load_actions() -> tuple[dict, ...]:
    path = REFERENCE_DIR / "action_library.json"
    if not path.exists():
        return tuple()
    with path.open("r", encoding="utf-8") as handle:
        return tuple(json.load(handle))


@lru_cache(maxsize=1)
def load_finance_schemes() -> tuple[dict, ...]:
    path = REFERENCE_DIR / "finance_schemes.json"
    if not path.exists():
        return tuple()
    with path.open("r", encoding="utf-8") as handle:
        return tuple(json.load(handle))


@lru_cache(maxsize=1)
def load_ncv() -> dict[str, dict]:
    rows = read_csv(REFERENCE_DIR / "ncv_reference.csv")
    return {row["activity_type"]: row for row in rows if row.get("activity_type")}


@lru_cache(maxsize=1)
def load_gwp_set() -> dict:
    path = REFERENCE_DIR / "gwp_sets.json"
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


@lru_cache(maxsize=1)
def load_templates() -> dict[str, list[dict]]:
    return {
        path.stem: read_csv(path)
        for path in sorted(TEMPLATE_DIR.glob("*.csv"))
        if path.exists()
    }


FY_PATTERN = re.compile(r"^\d{4}-\d{2}$")


def is_financial_year(value: str | None) -> bool:
    return bool(value and FY_PATTERN.match(value.strip()))


def indian_financial_year(period: str) -> str:
    """Map ``YYYY-MM`` / ``YYYY-MM-DD`` to an Indian financial year label."""
    text = (period or "").strip()
    match = re.match(r"^(\d{4})-(\d{2})", text)
    if not match:
        raise ValueError(f"Invalid period '{period}'; expected YYYY-MM")
    year, month = int(match.group(1)), int(match.group(2))
    if not 1 <= month <= 12:
        raise ValueError(f"Invalid month in period '{period}'")
    if month >= 4:
        return f"{year}-{str(year + 1)[-2:]}"
    return f"{year - 1}-{year % 100:02d}"


def available_years(activity_type: str) -> list[str]:
    years = {
        f.reporting_year
        for f in factors_by_activity().get(activity_type, [])
        if f.reporting_year
    }
    return sorted(years)


def dataset_manifest() -> dict:
    """Small, non-fabricated inventory used by the UI data-availability panel."""
    return {
        "factors": len(load_factors()),
        "available_factors": sum(1 for f in load_factors() if f.is_available),
        "unavailable_factors": sum(1 for f in load_factors() if not f.is_available),
        "benchmarks": len(load_benchmarks()),
        "interventions": len(load_interventions()),
        "textile_dyeing_factories": len(load_textile_dyeing()),
        "actions": len(load_actions()),
        "finance_schemes": len(load_finance_schemes()),
    }
