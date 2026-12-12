from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..engines import data_registry as registry
from ..engines import passport_engine
from ..models.database_models import Business, Passport, User
from ..models.schemas import PassportRequest
from ..security import assert_business_access, assert_passport_access, get_current_user

router = APIRouter(prefix="/api", tags=["passport"])


def _get_passport(db: Session, passport_id: str, user: User | None = None) -> Passport:
    row = db.scalar(select(Passport).where(Passport.passport_id == passport_id))
    if row is None:
        raise HTTPException(status_code=404, detail=f"Passport '{passport_id}' not found.")
    return assert_passport_access(db, user, row)


@router.get("/passport/reference-cases")
def reference_cases():
    return {
        "cases": list(registry.load_before_after()),
        "note": "Published equipment-level before/after record. No paired production history; "
        "the comparison is not causal and is not used for model training.",
    }


@router.post("/passport/generate", status_code=201)
def generate_passport(payload: PassportRequest, db: Session = Depends(get_db),
                      user: User | None = Depends(get_current_user)):
    business_name = payload.business_name
    if payload.business_id is not None:
        business = assert_business_access(db, user, payload.business_id)
        business_name = business_name or business.name

    if payload.implementation_id is not None:
        if payload.business_id is None: raise HTTPException(422,'Business is required for implementation evidence.')
        from .journey import prefill
        linked=prefill(payload.business_id,payload.implementation_id,payload.baseline_period,payload.current_period,db,user)
        payload=PassportRequest(**linked)
    record = passport_engine.generate(payload, business_name=business_name)
    from ..models.database_models import Activity, Document, ExampleWorkspace
    record['data_mode']='EXAMPLE / SIMULATED' if payload.business_id and db.scalar(select(ExampleWorkspace.id).where(ExampleWorkspace.business_id==payload.business_id)) else 'Business user-provided evidence'
    record['implementation_id']=payload.implementation_id
    if payload.business_id is not None:
        import re as _re
        business_row=db.get(Business,payload.business_id)
        # Cross-business reference guard: activity:/document: references must
        # belong to this business. Free-text references are kept as supplied.
        provenance=[]
        for ref in payload.document_references:
            match=_re.fullmatch(r'(activity|document):(\d+)', str(ref).strip())
            if match:
                kind, ref_id = match.group(1), int(match.group(2))
                owner = db.get(Activity if kind=='activity' else Document, ref_id)
                if owner is None or owner.business_id != payload.business_id:
                    raise HTTPException(status_code=422, detail={'code':'cross_business_reference','message':f'Reference {ref} does not belong to this business.'})
                provenance.append({'reference':ref,'type':kind,'id':ref_id,'status':'verified_business_record'})
            else:
                provenance.append({'reference':str(ref),'type':'supplied_text','status':'user_supplied_unverified'})
        record['evidence_provenance']=provenance
        record['business_profile']={
            'name':business_row.name,'sector':business_row.sector,
            'manufacturing_process':business_row.manufacturing_process,
            'location':business_row.location,'production_unit':business_row.production_unit,
            'msme_registration_recorded':bool(business_row.msme_registration),
        }
        from ..engines import business_context as _context, carbon_engine as _carbon
        from ..engines import finance_engine as _finance
        from ..models.schemas import FinanceCheckRequest as _FinanceReq
        summary=_carbon.emissions_summary(db,payload.business_id)
        record['carbon_accounting']={
            'basis':'Stored confirmed-activity inventory for this business (not only the two passport periods).',
            'by_scope_detail':summary['by_scope_detail'],'by_scope_labels':summary['by_scope_labels'],
            'mixed_inventory_emissions_label':summary['emissions_label'],
            'total_kg_co2e':summary['total_kg_co2e'],'total_t_co2e':summary['total_t_co2e'],
            'coverage':summary['coverage'],'blocked_activities':summary['blocked'],
            'note':'Scope totals use period-matched published factors. Blocked activities are excluded from totals and listed; unavailable values are never replaced with zero. Totals across scopes are inventory sums, not a certified footprint.',
        }
        energy_context=_context.energy(db,payload.business_id)
        by_period={row['period']:row for row in energy_context['periods']}
        def _period_view(period):
            row=by_period.get(period)
            if row is None: return {'period':period,'available':False,'reason':'No confirmed electricity record for this period.'}
            return {'period':period,'available':True,'electricity_kwh':row['electricity_kwh'],
                    'production_quantity':row['production_quantity'],'production_unit':row['production_unit'],
                    'energy_intensity_kwh_per_unit':row['intensity'],'activity_ids':row['activity_ids'],
                    'document_ids':row['document_ids'],'classification':'derived_from_confirmed_records'}
        record['energy_production']={'baseline':_period_view(payload.baseline_period),'current':_period_view(payload.current_period),
            'fuel_note':'Fuel quantities are reported in the impact endpoint per period; passport energy comparison is electricity-based.',
            'data_coverage':energy_context['data_coverage']}
        finance=_finance.check(db,_FinanceReq(business_id=payload.business_id))
        record['finance_readiness_summary']={'completeness_percent':finance['completeness_percent'],
            'available_documents':finance['available_documents'],'missing_documents':finance['missing_documents'],
            'note':'Documentation completeness only; not a loan approval probability. See Green finance for evidence categories.'}
        for limitation in (
            f"Stored-inventory coverage: {summary['coverage']['calculated']} of {summary['coverage']['activities']} activities calculated; {summary['coverage']['blocked']} blocked/excluded.",
        ):
            if limitation not in record['limitations']: record['limitations'].insert(0,limitation)
    record['document_hashes']=[{'document_id':d.id,'sha256':d.sha256} for d in db.scalars(select(Document).where(Document.business_id==payload.business_id)) if f'document:{d.id}' in payload.document_references]
    row = Passport(
        passport_id=record["passport_id"],
        business_id=payload.business_id,
        payload=record,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return record


@router.get("/passport/{passport_id}")
def get_passport(passport_id: str, db: Session = Depends(get_db), user: User | None = Depends(get_current_user)):
    return _get_passport(db, passport_id, user).payload


@router.get("/passport/{passport_id}/pdf")
def passport_pdf(passport_id: str, db: Session = Depends(get_db), user: User | None = Depends(get_current_user)):
    row = _get_passport(db, passport_id, user)
    try:
        pdf = passport_engine.build_pdf(row.payload)
    except Exception as exc:
        raise HTTPException(status_code=500, detail="PDF generation failed. Review the saved passport and try again.") from exc
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{passport_id}.pdf"'},
    )


@router.get("/reports/{passport_id}")
def report(passport_id: str, db: Session = Depends(get_db), user: User | None = Depends(get_current_user)):
    return passport_pdf(passport_id, db, user)
