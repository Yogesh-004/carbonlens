from __future__ import annotations

import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select, delete
from sqlalchemy.orm import Session

from ..database import get_db
from ..engines import carbon_engine, document_engine, validation_engine
from ..engines import document_providers
from ..models.database_models import Activity, Business, Document, DocumentLineItem, Production, User
from ..models.schemas import ActivityCreate, ActivityRead, ConfirmRequest, DocumentRead, ExtractRequest, ActivityCorrection
from ..security import (
    assert_activity_access, assert_business_access, assert_document_access, get_current_user,
    visible_business_ids,
)

router = APIRouter(prefix="/api", tags=["documents"])


def _period_from(values: dict) -> str | None:
    for key in ("billing_period_end", "billing_period_start", "invoice_date"):
        value = values.get(key)
        if value and re.match(r"^\d{4}-\d{2}", str(value)):
            return str(value)[:7]
    return None


def _get_document(db: Session, document_id: int, user: User | None = None) -> Document:
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail=f"Document {document_id} not found.")
    return assert_document_access(db, user, document)


@router.post("/documents/upload", response_model=DocumentRead, status_code=201)
def upload_document(
    business_id: int = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User | None = Depends(get_current_user),
):
    assert_business_access(db, user, business_id)
    suffix = __import__('pathlib').Path(file.filename or '').suffix.lower()
    expected_mime = {'.pdf': 'application/pdf', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg'}.get(suffix)
    if expected_mime and file.content_type not in (expected_mime, 'application/octet-stream', None):
        raise HTTPException(415, 'Document MIME type does not match its extension.')
    content = file.file.read(document_engine.MAX_UPLOAD_BYTES + 1)
    from .. import storage as _storage

    remote = _storage.config.STORAGE_BACKEND.strip().lower() == "supabase"
    try:
        if remote:
            # Validate/digest exactly as local, but store remotely by key.
            # Duplicate check happens BEFORE the remote write (no orphans).
            document_engine.validate_upload(file.filename or "upload", content)
            safe = document_engine.safe_filename(file.filename or "upload")
            import hashlib as _hashlib
            import uuid as _uuid
            digest = _hashlib.sha256(content).hexdigest()
            existing = db.scalar(select(Document).where(
                Document.business_id == business_id, Document.sha256 == digest))
            if existing is not None:
                raise HTTPException(status_code=409, detail={
                    "code": "duplicate_file",
                    "message": "This file has already been uploaded for this business.",
                    "document_id": existing.id})
            key = f"{business_id}/{_uuid.uuid4().hex}_{safe}"
            try:
                stored_reference = _storage.SupabaseStorage().save(key, content)
            except RuntimeError as exc:
                raise HTTPException(status_code=503, detail={
                    "code": "storage_unavailable", "message": "Object storage is unavailable; upload not stored."}) from exc
        else:
            path, digest, safe = document_engine.store_upload(
                business_id, file.filename or "upload", content
            )
            existing = db.scalar(
                select(Document).where(
                    Document.business_id == business_id, Document.sha256 == digest
                )
            )
            if existing is not None:
                path.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "duplicate_file",
                        "message": "This file has already been uploaded for this business.",
                        "document_id": existing.id,
                    },
                )
            stored_reference = str(path)
    except document_engine.DocumentError as exc:
        raise HTTPException(
            status_code=exc.status, detail={"code": exc.code, "message": str(exc)}
        ) from exc

    document = Document(
        business_id=business_id,
        filename=safe,
        sha256=digest,
        stored_path=stored_reference,
        status="uploaded",
        extraction_source="none",
    )
    db.add(document)
    try:
        db.commit()
    except Exception:
        # Keep storage and database consistent: if the metadata row cannot be
        # written, remove the just-uploaded object/file instead of leaving an
        # orphan that no API path can reach.
        db.rollback()
        try:
            if remote:
                _storage.SupabaseStorage().delete(stored_reference)
            else:
                from pathlib import Path as _Path
                _Path(stored_reference).unlink(missing_ok=True)
        except Exception:
            pass
        raise
    db.refresh(document)
    return document


@router.post("/documents/extract")
def extract_document(payload: ExtractRequest, db: Session = Depends(get_db),
                     user: User | None = Depends(get_current_user)):
    document = _get_document(db, payload.document_id, user)
    if document.status == "confirmed":
        raise HTTPException(status_code=409, detail="Confirmed documents cannot be re-extracted.")
    if not document.stored_path:
        raise HTTPException(status_code=409, detail="Document has no stored file.")
    from .. import storage as _storage

    try:
        with _storage.materialize(document.stored_path) as path:
            if path is None or not path.exists():
                raise HTTPException(status_code=410, detail="Stored file is missing from disk.")
            extracted = document_providers.extract(path, payload.provider, payload.language)
    except document_engine.DocumentError as exc:
        raise HTTPException(
            status_code=exc.status, detail={"code": exc.code, "message": str(exc)}
        ) from exc

    document.raw_extraction = extracted
    document.status = "extracted"
    document.extraction_source = extracted.get("provider", payload.provider)
    document.extraction_model = extracted.get('llm', {}).get('model') or (document_engine.GEMINI_MODEL if payload.provider == 'gemini' else ('industrial-rules-v1' if payload.provider == 'local' else payload.provider))
    document.document_type = extracted.get("document_type")
    document.document_number = extracted.get("document_number")
    document.supplier_name = extracted.get("supplier_name")
    document.invoice_date = extracted.get("invoice_date")
    document.total_amount_inr = extracted.get("total_amount_inr")
    document.extraction_warnings = extracted.get("extraction_warnings") or []

    db.execute(delete(DocumentLineItem).where(DocumentLineItem.document_id == document.id))
    for index, item in enumerate(extracted.get("line_items") or [], start=1):
        db.add(
            DocumentLineItem(
                document_id=document.id,
                line_number=index,
                description=item.get("description"),
                activity_type=item.get("activity_type"),
                quantity=item.get("quantity"),
                unit=item.get("unit"),
                amount_inr=item.get("amount_inr"),
                fuel_type=item.get("fuel_type"),
                material_name=item.get("material_name"),
            )
        )
    db.commit()
    db.refresh(document)

    validation = validation_engine.validate_extraction(extracted)
    return {
        "document": DocumentRead.model_validate(document).model_dump(),
        "extraction": extracted,
        "validation": validation,
        "extraction_source": document.extraction_source,
        "model": document.extraction_model,
    }


@router.post("/documents/confirm")
def confirm_document(payload: ConfirmRequest, db: Session = Depends(get_db),
                     user: User | None = Depends(get_current_user)):
    if not payload.confirmed:
        raise HTTPException(status_code=422, detail="Explicit confirmation is required.")
    document = _get_document(db, payload.document_id, user)
    if document.status == "confirmed":
        raise HTTPException(status_code=409, detail="Document is already confirmed.")

    period = payload.period or _period_from(payload.model_dump())
    if not period:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "period_required",
                "message": "A reporting period (YYYY-MM) is required before confirmation.",
            },
        )

    if payload.document_number:
        duplicate = db.scalar(
            select(Document).where(
                Document.business_id == document.business_id,
                Document.document_number == payload.document_number,
                Document.id != document.id,
                Document.status == "confirmed",
            )
        )
        if duplicate is not None:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "duplicate_invoice_number",
                    "message": f"Invoice number {payload.document_number} is already confirmed.",
                    "document_id": duplicate.id,
                },
            )

    items = payload.line_items
    is_production = payload.document_type == 'production_record'
    if is_production:
        valid_period, message = validation_engine.validate_period(period)
        if not valid_period or payload.production_quantity is None or not payload.production_unit:
            raise HTTPException(422, message or 'Production quantity and unit are required.')
        if db.scalar(select(Production).where(Production.business_id == document.business_id, Production.period == period)):
            raise HTTPException(409, 'Production already exists for this period. Review it before replacing evidence.')
        if items:
            raise HTTPException(422, 'Confirm production separately from energy activity lines.')
    if not items and not is_production:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "line_items_missing",
                "message": "At least one corrected line item is required.",
            },
        )

    checked = []
    all_errors = []
    seen_signatures = {}
    for index, item in enumerate(items, start=1):
        outcome = validation_engine.validate_activity(
            db,
            business_id=document.business_id,
            activity_type=item.activity_type or "",
            quantity=item.quantity,
            unit=item.unit,
            period=period,
            document_id=document.id,
        )
        checked.append(outcome)
        for error in outcome["errors"]:
            all_errors.append({"line": index, **error})
        # Lines are only stored after every line validates, so an identical
        # line repeated inside the same confirmation would otherwise pass
        # the database duplicate check. Compare after unit conversion.
        normalized = validation_engine.normalized_activity_quantity(item.quantity, item.unit)
        if normalized is not None:
            signature = (
                carbon_engine.resolve_activity_type(item.activity_type or ""),
                normalized[0],
                round(normalized[1], 9),
            )
            if signature in seen_signatures:
                all_errors.append({
                    "line": index,
                    "code": "duplicate_activity",
                    "message": "This line duplicates an earlier line in the same confirmation "
                               "(compared after unit conversion).",
                })
            else:
                seen_signatures[signature] = index
    if all_errors:
        raise HTTPException(
            status_code=422,
            detail={"code": "validation_failed", "errors": all_errors, "lines": checked},
        )

    created_ids = []
    production_id = None
    if is_production:
        production = Production(business_id=document.business_id, period=period,
                                quantity=payload.production_quantity, unit=payload.production_unit)
        db.add(production)
        db.flush()
        production_id = production.id
    for item in items:
        activity = Activity(
            business_id=document.business_id,
            document_id=document.id,
            activity_type=carbon_engine.resolve_activity_type(item.activity_type or ""),
            period=period,
            quantity=float(item.quantity),
            unit=item.unit,
            amount_inr=item.amount_inr,
            usage_purpose=item.description,
            source_type="document",
            validation_status="validated",
            confirmed=True,
            original_quantity=item.quantity,
            original_unit=item.unit,
        )
        db.add(activity)
        db.flush()
        created_ids.append(activity.id)
        carbon_engine.calculate_and_store(db, activity, commit=False)

    document.status = "confirmed"
    document.document_type = payload.document_type or document.document_type
    document.document_number = payload.document_number or document.document_number
    document.supplier_name = payload.supplier_name or document.supplier_name
    document.invoice_date = payload.invoice_date or document.invoice_date
    if payload.total_amount_inr is not None:
        document.total_amount_inr = payload.total_amount_inr
    original = document.raw_extraction or {}
    correction_history = []
    for field, value in payload.model_dump().items():
        if field in original and value is not None and original[field] != value:
            correction_history.append({'field': field, 'original_value': original[field], 'corrected_value': value,
                'corrected_at': datetime.now(timezone.utc).isoformat(), 'method': 'user_confirmation'})
    document.confirmed_values = {
        "field_correction_history": correction_history,
        "period": period,
        "line_items": [item.model_dump() for item in items],
        "corrections": payload.corrections or {},
        "energy_tariff": payload.energy_tariff,
        "production_quantity": payload.production_quantity,
        "production_unit": payload.production_unit,
        "confirmed_at": datetime.now(timezone.utc).isoformat(),
    }
    if document.extraction_source in (None, "none", "manual"):
        document.extraction_source = "manual"
    db.commit()

    return {
        "document_id": document.id,
        "status": document.status,
        "period": period,
        "activity_ids": created_ids,
        "production_id": production_id,
        "validation": checked,
    }


@router.get("/documents", response_model=list[DocumentRead])
def list_documents(business_id: int | None = None, db: Session = Depends(get_db),
                   user: User | None = Depends(get_current_user)):
    if business_id is not None:
        assert_business_access(db, user, business_id)
    query = select(Document).order_by(Document.id.desc())
    if business_id is not None:
        query = query.where(Document.business_id == business_id)
    elif user is not None:
        query = query.where(Document.business_id.in_(visible_business_ids(db, user) or set()))
    return db.scalars(query).all()


@router.post("/activities/manual", response_model=ActivityRead, status_code=201)
def create_manual_activity(payload: ActivityCreate, db: Session = Depends(get_db),
                           user: User | None = Depends(get_current_user)):
    assert_business_access(db, user, payload.business_id)
    outcome = validation_engine.validate_activity(
        db,
        business_id=payload.business_id,
        activity_type=payload.activity_type,
        quantity=payload.quantity,
        unit=payload.unit,
        period=payload.period,
        document_id=payload.document_id,
    )
    if not outcome["valid"]:
        raise HTTPException(
            status_code=422,
            detail={"code": "validation_failed", "errors": outcome["errors"], "warnings": outcome["warnings"]},
        )
    activity = Activity(
        business_id=payload.business_id,
        document_id=payload.document_id,
        activity_type=outcome["resolved_activity_type"],
        period=payload.period,
        quantity=payload.quantity,
        unit=payload.unit,
        amount_inr=payload.amount_inr,
        usage_purpose=payload.usage_purpose,
        source_type="manual",
        validation_status="validated",
        confirmed=True,
        original_quantity=payload.quantity,
        original_unit=payload.unit,
    )
    db.add(activity)
    db.commit()
    db.refresh(activity)
    carbon_engine.calculate_and_store(db, activity)
    db.refresh(activity)
    return activity


@router.get("/activities", response_model=list[ActivityRead])
def list_activities(business_id: int | None = None, db: Session = Depends(get_db),
                    user: User | None = Depends(get_current_user)):
    if business_id is not None:
        assert_business_access(db, user, business_id)
    query = select(Activity).order_by(Activity.period.desc(), Activity.id.desc())
    if business_id is not None:
        query = query.where(Activity.business_id == business_id)
    elif user is not None:
        query = query.where(Activity.business_id.in_(visible_business_ids(db, user) or set()))
    return db.scalars(query).all()


@router.put('/activities/{activity_id}', response_model=ActivityRead)
def correct_activity(activity_id: int, payload: ActivityCorrection, db: Session = Depends(get_db),
                     user: User | None = Depends(get_current_user)):
    activity = assert_activity_access(db, user, db.get(Activity, activity_id))
    checked = validation_engine.validate_activity(db, business_id=activity.business_id,
        activity_type=activity.activity_type, quantity=payload.quantity, unit=activity.unit,
        period=activity.period, document_id=activity.document_id, exclude_activity_id=activity.id)
    if not checked['valid']:
        raise HTTPException(422, {'errors': checked['errors']})
    if activity.document_id:
        document = db.get(Document, activity.document_id)
        values = dict(document.confirmed_values or {})
        values['activity_corrections'] = [*values.get('activity_corrections', []),
            {'activity_id': activity.id, 'previous_quantity': activity.quantity, 'quantity': payload.quantity, 'corrected_at': datetime.now(timezone.utc).isoformat()}]
        document.confirmed_values = values
    activity.quantity = payload.quantity
    carbon_engine.calculate_and_store(db, activity)
    db.refresh(activity)
    return activity


@router.get('/documents/{document_id}/original')
def original_document(document_id: int, business_id: int, db: Session = Depends(get_db),
                      user: User | None = Depends(get_current_user)):
    from fastapi.responses import FileResponse, RedirectResponse
    from pathlib import Path
    document=_get_document(db,document_id,user)
    if document.business_id != business_id: raise HTTPException(404,'Document not found in this business.')
    from .. import storage as _storage
    if _storage.is_object_key(document.stored_path):
        # Owner checked above; only now mint a short-lived signed URL.
        try:
            url=_storage.SupabaseStorage().signed_url(document.stored_path, _storage.config.SUPABASE_SIGNED_URL_TTL_SECONDS)
        except Exception as exc:
            raise HTTPException(503,'Document storage is unavailable.') from exc
        return RedirectResponse(url,status_code=302)
    path=Path(document.stored_path or '')
    if not path.is_file(): raise HTTPException(404,'Original file is unavailable.')
    return FileResponse(path,media_type=document_engine._mime_for(path.suffix.lower()),filename=document.filename,content_disposition_type='inline')
