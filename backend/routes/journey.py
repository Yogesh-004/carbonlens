from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..database import get_db
from ..models.database_models import *
from ..models.schemas import ImplementationRequest
from ..engines import business_context as context
from ..engines import tinyllama_engine
from ..security import assert_business_access, get_current_user
import io
import uuid

router=APIRouter(prefix='/api',tags=['business journey'])

def business(db,bid,user=None):
    if user is not None:
        return assert_business_access(db,user,bid)
    row=db.get(Business,bid)
    if row is None: raise HTTPException(404,'Business not found.')
    return row

@router.get('/local-model-status')
def local_status(): return tinyllama_engine.status()

@router.get('/businesses/{bid}/workflow')
def workflow(bid:int,db:Session=Depends(get_db),user=Depends(get_current_user)):
    business(db,bid,user);return context.workflow(db,bid)

@router.get('/businesses/{bid}/energy')
def energy(bid:int,db:Session=Depends(get_db),user=Depends(get_current_user)):
    business(db,bid,user);return context.energy(db,bid)

@router.post('/businesses/{bid}/analyze')
def analyze(bid:int,db:Session=Depends(get_db),user=Depends(get_current_user)):
    business(db,bid,user);return context.generate_observations(db,bid)

@router.get('/businesses/{bid}/recommendations')
def recommendations(bid:int,db:Session=Depends(get_db),user=Depends(get_current_user)):
    business(db,bid,user);return context.recommendations(db,bid)

@router.post('/businesses/{bid}/recommendations/{rid}/select')
def select_recommendation(bid:int,rid:int,db:Session=Depends(get_db),user=Depends(get_current_user)):
    business(db,bid,user);row=db.get(Recommendation,rid)
    if row is None or row.business_id!=bid: raise HTTPException(404,'Recommendation not found in this business.')
    if row.input_hash!=context.context_hash(db,bid): raise HTTPException(409,'Business inputs changed. Recalculate this recommendation before planning.')
    estimate=row.payload.get('estimate') or {}
    if estimate.get('capex_inr') is None or estimate.get('annual_savings_inr') is None:
        raise HTTPException(422,'Investment cost and supported savings are required.')
    row.selected=True;db.commit();return {'selected':True,'recommendation_id':rid}

@router.get('/businesses/{bid}/investment-options')
def options(bid:int,db:Session=Depends(get_db),user=Depends(get_current_user)):
    business(db,bid,user);return context.projects(db,bid)

def _measured_passports(db,bid):
    measured={}
    for row in db.scalars(select(Passport).where(Passport.business_id==bid)):
        impl=(row.payload or {}).get('implementation_id')
        if impl: measured.setdefault(impl,[]).append(row)
    return measured

@router.get('/businesses/{bid}/implementations')
def implementations(bid:int,db:Session=Depends(get_db),user=Depends(get_current_user)):
    business(db,bid,user)
    from ..engines import impact_engine
    measured=_measured_passports(db,bid)
    return [{'id':r.id,'plan_id':r.plan_id,'status':r.status,
             'lifecycle_status':impact_engine.lifecycle_status(r.status,has_impact_evidence=r.id in measured),
             **r.payload} for r in db.scalars(select(Implementation).where(Implementation.business_id==bid).order_by(Implementation.id.desc()))]

@router.get('/businesses/{bid}/investment-tracking')
def investment_tracking(bid:int,db:Session=Depends(get_db),user=Depends(get_current_user)):
    business(db,bid,user)
    from ..engines import impact_engine
    fingerprint=context.context_hash(db,bid)
    measured=_measured_passports(db,bid)
    items=[]
    for r in db.scalars(select(Recommendation).where(Recommendation.business_id==bid).order_by(Recommendation.id.desc())):
        estimate=r.payload.get('estimate') or {}
        items.append({'source_type':'recommendation','recommendation_id':r.id,'kind':r.kind,
            'name':r.payload.get('name') or r.kind,
            'lifecycle_status':'selected' if r.selected else 'recommended','stale':r.input_hash!=fingerprint,
            'estimated_capital_cost_inr':estimate.get('capex_inr'),'actual_cost_inr':None,
            'expected_annual_energy_savings_kwh':estimate.get('annual_energy_savings_kwh'),
            'expected_annual_carbon_reduction_kg':estimate.get('annual_carbon_reduction_kg'),
            'expected_annual_savings_inr':estimate.get('annual_savings_inr'),
            'measured_energy_saving_kwh':None,'measured_note':'Estimate only; no implementation record links this recommendation to measured impact.',
            'classification':'engineering_estimate_not_measured'})
    implementations_by_plan={}
    for row in db.scalars(select(Implementation).where(Implementation.business_id==bid).order_by(Implementation.id.desc())):
        implementations_by_plan[row.plan_id]=row
    for plan in db.scalars(select(InvestmentPlan).where(InvestmentPlan.business_id==bid).order_by(InvestmentPlan.id.desc())):
        result=plan.result_payload or {}; totals=result.get('totals') or {}
        impl=implementations_by_plan.get(plan.id)
        for project in result.get('selected') or []:
            metrics=project.get('financial_metrics') or {}
            items.append({'source_type':'plan_project','plan_id':plan.id,'implementation_id':impl.id if impl else None,
                'project_id':project.get('project_id'),'recommendation_id':project.get('recommendation_id'),
                'name':project.get('name'),
                'lifecycle_status':impact_engine.lifecycle_status(impl.status,has_impact_evidence=bool(impl and impl.id in measured)) if impl else 'selected',
                'implementation_status':impl.status if impl else None,
                'estimated_capital_cost_inr':project.get('cost_inr') if project.get('cost_inr') is not None else metrics.get('capex_inr'),
                'actual_cost_inr':(impl.payload or {}).get('actual_cost_inr') if impl else None,
                'implementation_date':(impl.payload or {}).get('implementation_date') if impl else None,
                'evidence_references':(impl.payload or {}).get('evidence_references') or [] if impl else [],
                'expected_annual_energy_savings_kwh':project.get('annual_energy_savings_kwh'),
                'expected_annual_carbon_reduction_kg':project.get('annual_carbon_reduction_kg'),
                'expected_annual_savings_inr':project.get('annual_savings_inr'),
                'measured_energy_saving_kwh':None,'measured_note':'See the implementation entry for this plan for measured period savings, where a linked passport exists.',
                'classification':'optimizer_estimate_not_measured'})
    for impl in implementations_by_plan.values():
        plan=db.get(InvestmentPlan,impl.plan_id); totals=(plan.result_payload or {}).get('totals') or {} if plan else {}
        linked=measured.get(impl.id) or []
        latest=linked[-1].payload if linked else {}
        production=latest.get('production') or {}; financial=latest.get('financial') or {}
        items.append({'source_type':'implementation','implementation_id':impl.id,'plan_id':impl.plan_id,
            'name':'; '.join(p.get('name','') for p in ((plan.result_payload or {}).get('selected') or [])) or f'Plan {impl.plan_id}',
            'lifecycle_status':impact_engine.lifecycle_status(impl.status,has_impact_evidence=bool(linked)),
            'implementation_status':impl.status,
            'estimated_capital_cost_inr':totals.get('investment_inr'),
            'actual_cost_inr':(impl.payload or {}).get('actual_cost_inr'),
            'implementation_date':(impl.payload or {}).get('implementation_date'),
            'evidence_references':(impl.payload or {}).get('evidence_references') or [],
            'expected_annual_energy_savings_kwh':totals.get('annual_energy_savings_kwh'),
            'expected_annual_carbon_reduction_kg':totals.get('annual_carbon_reduction_kg'),
            'expected_annual_savings_inr':totals.get('annual_net_savings_inr'),
            'measured_energy_saving_kwh':production.get('production_normalized_saving_kwh'),
            'measured_period_savings_inr':financial.get('period_savings_inr'),
            'measured_classification':'calculated_from_matched_records_not_independently_verified' if linked else None,
            'measured_note':('From linked passport '+str(latest.get('passport_id'))) if linked else 'No linked passport/impact evidence yet; measured savings are unavailable, not zero.',
            'linked_passport_ids':[p.passport_id for p in linked]})
    return {'business_id':bid,'items':items,
            'note':'Recommended and selected are not approved or implemented. Measured values appear only where linked passport evidence exists; missing expenditure/evidence stays null.'}

@router.post('/businesses/{bid}/implementations')
def save_implementation(bid:int,payload:ImplementationRequest,db:Session=Depends(get_db),user=Depends(get_current_user)):
    business(db,bid,user);plan=db.get(InvestmentPlan,payload.plan_id)
    if plan is None or plan.business_id!=bid: raise HTTPException(404,'Plan not found in this business.')
    if (plan.result_payload or {}).get('status')!='optimal' or not plan.result_payload.get('selected'): raise HTTPException(422,'Select a feasible, non-empty investment plan.')
    example=db.scalar(select(ExampleWorkspace.id).where(ExampleWorkspace.business_id==bid))
    if payload.simulated and not example: raise HTTPException(422,'Simulated implementation is restricted to a Guided Example workspace.')
    if (plan.result_payload or {}).get('evidence_mode')=='published_case_demonstration' and not example: raise HTTPException(422,'Published reference cases are not an implementation plan for this business.')
    row=db.scalar(select(Implementation).where(Implementation.business_id==bid,Implementation.plan_id==payload.plan_id))
    previous=row.payload if row else {}
    history=previous.get('history',[])+[{'status':payload.status,'recorded_at':__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat()}]
    data={**payload.model_dump(),'history':history,'plan_snapshot':plan.result_payload}
    if row: row.status=payload.status;row.payload=data
    else: row=Implementation(business_id=bid,plan_id=plan.id,status=payload.status,payload=data);db.add(row)
    db.commit();return {'id':row.id,**data}

@router.get('/businesses/{bid}/passport-prefill')
def prefill(bid:int,implementation_id:int,baseline_period:str,current_period:str,db:Session=Depends(get_db),user=None):
    owner=business(db,bid,user);item=db.get(Implementation,implementation_id)
    if item is None or item.business_id!=bid: raise HTTPException(404,'Implementation not found in this business.')
    date=item.payload.get('implementation_date')
    if not date or item.status not in ('implemented','awaiting_performance_evidence','evidence_available'): raise HTTPException(422,'Implementation evidence is pending.')
    if not baseline_period < date[:7] <= current_period: raise HTTPException(422,'Choose a baseline before implementation and a current period on or after implementation.')
    rows={r['period']:r for r in context.energy(db,bid)['periods']}
    if baseline_period not in rows or current_period not in rows: raise HTTPException(422,'Confirmed energy records are required for both selected periods.')
    before,after=rows[baseline_period],rows[current_period]
    plan=db.get(InvestmentPlan,item.plan_id);selected=plan.result_payload['selected']
    same=before['production_unit']==after['production_unit']
    return {'business_id':bid,'business_name':owner.name,'intervention_name':'; '.join(p['name'] for p in selected),
      'equipment':', '.join(sorted({p['equipment_type'] for p in selected if p.get('equipment_type')})) or None,
      'implementation_id':item.id,'intervention_details':item.payload.get('operating_changes'),
      'baseline_period':baseline_period,'current_period':current_period,'baseline_energy_kwh':before['electricity_kwh'],'current_energy_kwh':after['electricity_kwh'],
      'baseline_production':before['production_quantity'] if same else None,'current_production':after['production_quantity'] if same else None,'production_unit':after['production_unit'] if same else None,
      'investment_inr':item.payload.get('actual_cost_inr'),'expected_savings_inr':plan.result_payload['totals'].get('annual_net_savings_inr'),
      'electricity_tariff_inr_per_kwh':after['tariff'],
      'document_references':[f'document:{i}' for i in before['document_ids']+after['document_ids']]+[f'implementation:{item.id}']}

@router.post('/examples/initialize')
def initialize(db:Session=Depends(get_db),user=Depends(get_current_user)):
    row=Business(name='EXAMPLE LoomWorks Textile '+uuid.uuid4().hex[:6],sector='Textile',manufacturing_process='knitting',location='Tiruppur, Tamil Nadu',production_unit='kg',owner_user_id=user.id if user else None)
    db.add(row);db.flush();db.add(ExampleWorkspace(business_id=row.id));db.add(Equipment(business_id=row.id,equipment_type='lighting',quantity=10,rated_power_kw=.06,operating_hours_per_day=8,age_years=5));db.commit()
    return {'business_id':row.id,'label':'EXAMPLE - hypothetical inputs, actual engine calculations'}

@router.post('/examples/{bid}/reset')
def reset(bid:int,db:Session=Depends(get_db),user=Depends(get_current_user)):
    business(db,bid,user)
    record=db.scalar(select(ExampleWorkspace).where(ExampleWorkspace.business_id==bid))
    if record is None: raise HTTPException(403,'Only a Guided Example can be reset.')
    record.active=False;db.commit()
    return initialize(db,user)  # Archive old example evidence; never delete user records.

@router.get('/examples/{bid}/document/{period}')
def example_document(bid:int,period:str,db:Session=Depends(get_db),user=Depends(get_current_user)):
    business(db,bid,user)
    if not db.scalar(select(ExampleWorkspace.id).where(ExampleWorkspace.business_id==bid)): raise HTTPException(403,'Example documents belong to example workspaces only.')
    if period not in ('2025-04','2025-06'): raise HTTPException(422,'Example periods: 2025-04 and 2025-06.')
    from reportlab.pdfgen import canvas
    quantity=2400 if period=='2025-04' else 1800
    buffer=io.BytesIO();pdf=canvas.Canvas(buffer)
    lines=['EXAMPLE ELECTRICITY BILL - SIMULATED INPUT','Supplier: EXAMPLE Utility',f'Invoice Number: EXAMPLE-{bid}-{period}',f'Invoice Date: {period}-28',f'Billing Period: {period}',f'Billed Units: {quantity} kWh','Energy Tariff: 8 INR/kWh',f'Total Amount INR: {quantity*8}','Not a real customer document. Never used for ML training.']
    for i,line in enumerate(lines): pdf.drawString(40,800-i*28,line)
    pdf.save();return Response(buffer.getvalue(),media_type='application/pdf')

@router.get('/businesses/{bid}/finance-context')
def finance_context(bid:int,db:Session=Depends(get_db),user=Depends(get_current_user)):
    business(db,bid,user)
    from ..models.schemas import FinanceCheckRequest
    from ..engines.finance_engine import check
    last=db.scalar(select(FinanceAssessment).where(FinanceAssessment.business_id==bid).order_by(FinanceAssessment.id.desc()))
    inputs=(last.payload or {}).get('inputs',{}) if last else {'business_id':bid}
    return {'inputs':inputs,'result':check(db,FinanceCheckRequest(**inputs))}
