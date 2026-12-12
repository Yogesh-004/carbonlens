"""Unit normalization with explicit, dimension-safe conversions.

Only conversions that are physically valid without extra reference data are
performed. Cross-dimension conversions (for example litres to kilograms) raise
``UnitConversionError`` because they require a verified density, which the
reference pack does not supply.
"""
from __future__ import annotations

from dataclasses import dataclass

# base units: kg, MJ, litre, km
# "mt" is a metric tonne (1,000 kg) in Indian business usage, never a
# megatonne (1e9 kg); the previous 1e9 factor overstated mass by 1e6.
_DIMENSIONS = {
    "mass": {"mg": 1e-6, "g": 0.001, "kg": 1.0, "tonne": 1000.0, "t": 1000.0, "mt": 1000.0},
    "energy": {"MJ": 1.0, "GJ": 1000.0, "TJ": 1e6, "kWh": 3.6, "MWh": 3600.0, "Wh": 0.0036},
    "volume": {"ml": 0.001, "l": 1.0, "litre": 1.0, "litres": 1.0, "m3": 1000.0},
    "distance": {"m": 0.001, "km": 1.0, "mile": 1.609344, "miles": 1.609344},
    "count": {"unit": 1.0, "units": 1.0, "piece": 1.0, "pieces": 1.0, "nos": 1.0},
}

ALIASES = {
    "kwh": "kWh",
    "mwh": "MWh",
    "wh": "Wh",
    "mj": "MJ",
    "gj": "GJ",
    "tj": "TJ",
    "kg": "kg",
    "g": "g",
    "mg": "mg",
    "t": "t",
    "tonne": "tonne",
    "tonnes": "tonne",
    "mt": "mt",
    "metric_tonne": "mt",
    "metric_tonnes": "mt",
    "metric_ton": "mt",
    "metric_tons": "mt",
    "l": "l",
    "lt": "l",
    "ltr": "l",
    "litre": "litre",
    "litres": "litres",
    "ml": "ml",
    "m3": "m3",
    "cum": "m3",
    "km": "km",
    "kms": "km",
    "mile": "mile",
    "miles": "miles",
    "unit": "unit",
    "units": "unit",
    "nos": "nos",
    "piece": "piece",
    "pieces": "pieces",
}


class UnitConversionError(ValueError):
    """Raised when a conversion is not possible without extra reference data."""

    def __init__(self, message: str, reason: str = "unsupported_conversion"):
        super().__init__(message)
        self.reason = reason


def normalize_unit(unit: str | None) -> str:
    if not unit:
        raise UnitConversionError("A unit is required.", "missing_unit")
    cleaned = str(unit).strip()
    if cleaned in ALIASES:
        return ALIASES[cleaned]
    lowered = cleaned.lower()
    if lowered in ALIASES:
        return ALIASES[lowered]
    return cleaned


def dimension_of(unit: str) -> str | None:
    try:
        canonical = normalize_unit(unit)
    except UnitConversionError:
        return None
    for dimension, table in _DIMENSIONS.items():
        if canonical in table:
            return dimension
    return None


def supported_units() -> dict[str, list[str]]:
    return {dimension: sorted(table) for dimension, table in _DIMENSIONS.items()}


@dataclass(frozen=True)
class Conversion:
    value: float
    from_unit: str
    to_unit: str
    factor: float


def convert(value: float, from_unit: str, to_unit: str) -> Conversion:
    src = normalize_unit(from_unit)
    dst = normalize_unit(to_unit)
    if src == dst:
        return Conversion(float(value), src, dst, 1.0)
    src_dim = dimension_of(src)
    dst_dim = dimension_of(dst)
    if src_dim is None:
        raise UnitConversionError(f"Unknown unit '{from_unit}'.", "unknown_unit")
    if dst_dim is None:
        raise UnitConversionError(f"Unknown unit '{to_unit}'.", "unknown_unit")
    if src_dim != dst_dim:
        raise UnitConversionError(
            f"Cannot convert {src} ({src_dim}) to {dst} ({dst_dim}) without "
            "additional reference data such as density or calorific value.",
            "incompatible_dimensions",
        )
    factor = _DIMENSIONS[src_dim][src] / _DIMENSIONS[dst_dim][dst]
    return Conversion(float(value) * factor, src, dst, factor)
