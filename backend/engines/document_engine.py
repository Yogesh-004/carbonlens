"""Document Intelligence: safe storage, PDF handling and Gemini extraction.

The extraction prompt explicitly forbids inventing values. When no API key is
configured the endpoint returns a clear ``extraction_unavailable`` response and
the caller must use manual entry instead.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import re
import uuid
from pathlib import Path

from ..config import (
    ALLOWED_UPLOAD_EXTENSIONS,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    MAX_UPLOAD_BYTES,
    UPLOAD_DIR,
)

SUPPORTED_DOCUMENT_TYPES = [
    "electricity_bill",
    "diesel_bill",
    "lpg_bill",
    "petrol_receipt",
    "material_invoice",
    "production_record",
]

EXTRACTION_FIELDS = [
    "document_type",
    "document_number",
    "supplier_name",
    "consumer_id",
    "billing_period_start",
    "billing_period_end",
    "invoice_date",
    "total_amount_inr",
    "energy_tariff",
    "production_quantity",
    "production_unit",
    "equipment_information",
    "source_page",
    "extraction_warnings",
]


class DocumentError(ValueError):
    def __init__(self, message: str, code: str = "document_error", status: int = 400):
        super().__init__(message)
        self.code = code
        self.status = status


def safe_filename(filename: str) -> str:
    name = Path(filename or "upload").name
    name = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    name = name.strip("._") or "upload"
    return name[:120]


def validate_upload(filename: str, content: bytes) -> str:
    suffix = Path(filename or "").suffix.lower()
    if suffix not in ALLOWED_UPLOAD_EXTENSIONS:
        raise DocumentError(
            f"Unsupported file type '{suffix}'. Allowed: PDF, JPG, JPEG, PNG.",
            "unsupported_file_type",
            415,
        )
    if not content:
        raise DocumentError("Uploaded file is empty.", "empty_file", 400)
    if len(content) > MAX_UPLOAD_BYTES:
        raise DocumentError(
            f"File exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.",
            "file_too_large",
            413,
        )
    signatures = {'.pdf': b'%PDF-', '.png': b'\x89PNG\r\n\x1a\n', '.jpg': b'\xff\xd8\xff', '.jpeg': b'\xff\xd8\xff'}
    if not content.startswith(signatures[suffix]):
        raise DocumentError('File contents do not match the declared document format.', 'invalid_signature', 422)
    return suffix


def store_upload(business_id: int, filename: str, content: bytes) -> tuple[Path, str, str]:
    suffix = validate_upload(filename, content)
    safe = safe_filename(filename)
    digest = hashlib.sha256(content).hexdigest()
    folder = UPLOAD_DIR / str(business_id)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{uuid.uuid4().hex}_{safe}"
    target.write_bytes(content)
    return target, digest, safe


def _mime_for(suffix: str) -> str:
    return {
        ".pdf": "application/pdf",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
    }.get(suffix, "application/octet-stream")


def pdf_text(path: Path, max_pages: int = 5) -> str:
    try:
        from pypdf import PdfReader
    except Exception:  # pragma: no cover - optional dependency
        return ""
    try:
        reader = PdfReader(str(path))
        chunks = []
        for page in reader.pages[:max_pages]:
            chunks.append(page.extract_text() or "")
        return "\n".join(chunks).strip()
    except Exception:
        return ""


def render_pdf_pages(path: Path, max_pages: int = 3) -> list[bytes]:
    try:
        import pymupdf  # type: ignore
    except Exception:
        try:
            import fitz as pymupdf  # type: ignore
        except Exception:
            return []
    images: list[bytes] = []
    try:
        document = pymupdf.open(str(path))
        for index in range(min(max_pages, document.page_count)):
            page = document.load_page(index)
            pixmap = page.get_pixmap(dpi=150)
            images.append(pixmap.tobytes("png"))
        document.close()
    except Exception:
        return images
    return images


EXTRACTION_PROMPT = """You are an industrial document data extractor for an Indian MSME carbon
accounting platform.

Extract ONLY information that is visibly present in the supplied document. Do not
guess, infer, complete, or calculate anything. If a field is not present, return
null for that field. Never calculate emissions or totals that are not printed.

Return a single JSON object with exactly these keys:
{
  "document_type": one of ["electricity_bill","diesel_bill","lpg_bill","petrol_receipt","material_invoice","production_record","unknown"],
  "document_number": string or null,
  "supplier_name": string or null,
  "consumer_id": string or null,
  "billing_period_start": "YYYY-MM-DD" or null,
  "billing_period_end": "YYYY-MM-DD" or null,
  "invoice_date": "YYYY-MM-DD" or null,
  "total_amount_inr": number or null,
  "energy_tariff": number or null,
  "production_quantity": number or null,
  "production_unit": string or null,
  "equipment_information": string or null,
  "source_page": integer or null,
  "extraction_warnings": [string],
  "line_items": [
    {
      "description": string or null,
      "activity_type": one of ["grid_electricity","diesel","lpg","petrol","natural_gas","cotton_fibre","cotton_yarn","polyester_fibre","polyester_yarn","steel","paper_packaging","plastic_packaging","road_freight"] or null,
      "quantity": number or null,
      "unit": string or null,
      "amount_inr": number or null,
      "fuel_type": string or null,
      "material_name": string or null
    }
  ]
}

Rules:
- Use the printed consumption quantity for electricity (kWh) or fuel quantity with
  its printed unit. Do not convert units.
- One line item per metered fuel/material entry. For an electricity bill there is
  normally one line item for total consumption.
- Preserve the printed document number exactly.
- Add a warning to extraction_warnings if a value is ambiguous or illegible.
Return JSON only, with no markdown fences."""


def extraction_available() -> bool:
    return bool(GEMINI_API_KEY)


def extract_with_gemini(path: Path, suffix: str) -> dict:
    if not GEMINI_API_KEY:
        raise DocumentError(
            "Gemini extraction is not configured. Set GEMINI_API_KEY in backend/.env "
            "or use manual activity entry.",
            "extraction_unavailable",
            503,
        )
    import httpx
    # Native inline PDF support preserves every page and avoids a renderer/SDK dependency.
    parts = [{"text": EXTRACTION_PROMPT}, {"inline_data": {
        "mime_type": _mime_for(suffix),
        "data": base64.b64encode(path.read_bytes()).decode("ascii"),
    }}]
    try:
        response = httpx.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent",
            headers={"x-goog-api-key": GEMINI_API_KEY},
            json={"contents": [{"role": "user", "parts": parts}],
                  "generationConfig": {"responseMimeType": "application/json", "temperature": 0}},
            timeout=90,
        )
        response.raise_for_status()
        candidates = response.json().get("candidates", [])
        raw = "".join(p.get("text", "") for p in candidates[0].get("content", {}).get("parts", [])) if candidates else ""
    except Exception as exc:
        raise DocumentError(
            "Gemini extraction failed. Check the server API configuration or use manual entry.", "extraction_failed", 502
        ) from exc

    raw = raw.strip()
    if not raw:
        raise DocumentError(
            "Gemini returned an empty response.", "extraction_empty", 502
        )
    raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.MULTILINE).strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise DocumentError(
            "Gemini returned invalid JSON.", "extraction_invalid_json", 502
        ) from exc
    return normalize_extraction(data)


def _float_or_none(value):
    if value is None or value == "":
        return None
    try:
        number = float(str(value).replace(",", ""))
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def normalize_extraction(data: dict) -> dict:
    if not isinstance(data, dict):
        raise DocumentError("Extraction result is not a JSON object.", "extraction_invalid_json", 502)

    result = {key: data.get(key) for key in EXTRACTION_FIELDS}
    result["total_amount_inr"] = _float_or_none(result.get("total_amount_inr"))
    result["energy_tariff"] = _float_or_none(result.get("energy_tariff"))
    result["production_quantity"] = _float_or_none(result.get("production_quantity"))
    if not isinstance(result.get("extraction_warnings"), list):
        result["extraction_warnings"] = []

    items = data.get("line_items")
    if not isinstance(items, list) or not items:
        items = []
        if data.get("electricity_consumption_kwh") is not None:
            items.append(
                {
                    "description": "Electricity consumption",
                    "activity_type": "grid_electricity",
                    "quantity": data.get("electricity_consumption_kwh"),
                    "unit": "kWh",
                }
            )
        elif data.get("fuel_quantity") is not None:
            fuel = (data.get("fuel_type") or "").lower()
            mapping = {"diesel": "diesel", "lpg": "lpg", "petrol": "petrol", "natural gas": "natural_gas"}
            items.append(
                {
                    "description": data.get("fuel_type"),
                    "activity_type": mapping.get(fuel, fuel or None),
                    "quantity": data.get("fuel_quantity"),
                    "unit": data.get("fuel_unit"),
                    "fuel_type": data.get("fuel_type"),
                }
            )
        elif data.get("material_quantity") is not None:
            items.append(
                {
                    "description": data.get("material_name"),
                    "activity_type": (data.get("material_name") or "").lower().replace(" ", "_") or None,
                    "quantity": data.get("material_quantity"),
                    "unit": data.get("material_unit"),
                    "material_name": data.get("material_name"),
                }
            )

    normalized_items = []
    for item in items:
        if not isinstance(item, dict):
            continue
        normalized_items.append(
            {
                "description": item.get("description"),
                "activity_type": item.get("activity_type"),
                "quantity": _float_or_none(item.get("quantity")),
                "unit": item.get("unit"),
                "amount_inr": _float_or_none(item.get("amount_inr")),
                "fuel_type": item.get("fuel_type"),
                "material_name": item.get("material_name"),
            }
        )
    result["line_items"] = normalized_items
    return result


def document_type_choices() -> list[dict]:
    return [
        {"value": "electricity_bill", "label": "Electricity bill", "default_activity": "grid_electricity", "default_unit": "kWh"},
        {"value": "diesel_bill", "label": "Diesel bill", "default_activity": "diesel", "default_unit": "kg"},
        {"value": "lpg_bill", "label": "LPG bill", "default_activity": "lpg", "default_unit": "kg"},
        {"value": "petrol_receipt", "label": "Petrol receipt", "default_activity": "petrol", "default_unit": "kg"},
        {"value": "material_invoice", "label": "Raw material invoice", "default_activity": None, "default_unit": "kg"},
        {"value": "production_record", "label": "Production record", "default_activity": None, "default_unit": "kg"},
    ]
