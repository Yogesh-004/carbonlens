"""Business-owned orchestration. Snapshots and hashes prevent stale project transfer."""
import hashlib
import json
from sqlalchemy import select
from ..models.database_models import Business, Activity, Production, Equipment, Document, Recommendation, InvestmentPlan, Implementation, Passport, FinanceAssessment, ExampleWorkspace
from . import carbon_engine, industrial_engine
from .units import convert

def context_hash(db, bid):
    values = []
    for cls in (Activity, Production, Equipment, Document):
        values.append([{c.name:getattr(row,c.name) for c in cls.__table__.columns} for row in db.scalars(select(cls).where(cls.business_id==bid).order_by(cls.id))])
    business=db.get(Business,bid)
    values.append({c.name:getattr(business,c.name) for c in Business.__table__.columns})
    return hashlib.sha256(json.dumps(values,default=str,sort_keys=True).encode()).hexdigest()

def energy(db, bid):
    business=db.get(Business,bid)
    periods={}
    for activity in db.scalars(select(Activity).where(Activity.business_id==bid,Activity.confirmed==True,Activity.activity_type=='grid_electricity').order_by(Activity.period)):
        try: quantity=convert(activity.quantity,activity.unit,'kWh').value
        except ValueError: continue
        row=periods.setdefault(activity.period,{'period':activity.period,'electricity_kwh':0,'expenditure_inr':None,'activity_ids':[],'document_ids':[],'tariff':None,'production_quantity':None,'production_unit':None,'intensity':None})
        row['electricity_kwh']+=quantity
        row['activity_ids'].append(activity.id)
        if activity.amount_inr is not None: row['expenditure_inr']=(row['expenditure_inr'] or 0)+activity.amount_inr
        if activity.document_id:
            row['document_ids'].append(activity.document_id)
            document=db.get(Document,activity.document_id)
            raw=document.raw_extraction or {}
            row['tariff']=raw.get('energy_tariff')
            if activity.amount_inr is None and document.total_amount_inr is not None:
                row['expenditure_inr']=(row['expenditure_inr'] or 0)+document.total_amount_inr
            row['billing_period_start']=raw.get('billing_period_start')
            row['billing_period_end']=raw.get('billing_period_end')
    for production in db.scalars(select(Production).where(Production.business_id==bid)):
        if production.period in periods:
            row=periods[production.period]
            row.update(production_quantity=production.quantity,production_unit=production.unit,
                       intensity=row['electricity_kwh']/production.quantity if production.quantity>0 else None)
    rows=[periods[p] for p in sorted(periods)]
    previous,latest=(rows[-2] if len(rows)>1 else None),(rows[-1] if rows else None)
    comparison=None
    if previous and latest:
        # Calendar-month records are compared as recorded, with duration caveat.
        change=latest['electricity_kwh']-previous['electricity_kwh']
        comparison={'change_kwh':change,'percent':change/previous['electricity_kwh']*100 if previous['electricity_kwh'] else None,
          'basis':'Recorded reporting-month totals; exact billing durations must be reviewed before attributing efficiency changes.',
          'comparable_duration_verified':False}
    benchmark=None
    if latest and latest['production_unit'] and latest['production_unit'].lower()=='kg':
        benchmark=industrial_engine.benchmark(business.manufacturing_process or '',latest['electricity_kwh'],latest['production_quantity'])
    return {'business_id':bid,'periods':rows,'latest':latest,'previous':previous,'comparison':comparison,'benchmark':benchmark,
       'forecast':{'available':False,'message':'Forecast not available yet. Upload additional historical electricity records. The steel model cannot forecast this business from monthly bills.'},
       'source':'Confirmed business activities and matched production records','input_hash':context_hash(db,bid)}

def generate_observations(db,bid):
    data=energy(db,bid); snapshot=data['input_hash']; latest=data['latest']; findings=[]
    if latest:
        findings.append({'action_id':'inventory-review','name':'Review electricity use and operating records','applicability':'investigation_recommended',
            'reason':f"Recorded {latest['electricity_kwh']:g} kWh in {latest['period']}. Review production and operating hours before selecting equipment measures.",
            'evidence':latest,'estimate':None,'source_url':None,'missing_inputs':['Equipment measurements for quantified savings']})
    if data['comparison'] and data['comparison']['change_kwh']>0:
        findings.append({'action_id':'consumption-change','name':'Investigate increased recorded consumption','applicability':'investigation_recommended',
            'reason':f"Recorded consumption increased by {data['comparison']['change_kwh']:g} kWh. Billing duration, output and operating conditions may explain the change.",
            'evidence':data['comparison'],'estimate':None,'source_url':None,'missing_inputs':['Comparable billing duration','Production and operating conditions']})
    benchmark=data.get('benchmark') or {}
    if benchmark.get('comparison') and benchmark['comparison'].get('difference',0)>0:
        findings.append({'action_id':'benchmark-review','name':'Review energy intensity against the process reference','applicability':'investigation_recommended',
            'reason':'Recorded intensity exceeds the compatible historical reference. This is a screening comparison, not an equipment diagnosis.',
            'evidence':benchmark,'estimate':None,'source_url':None,'missing_inputs':['Process boundary and equipment measurements']})
    for finding in findings:
        existing=db.scalar(select(Recommendation).where(Recommendation.business_id==bid,Recommendation.kind==finding['action_id']).order_by(Recommendation.id.desc()))
        if existing and existing.input_hash==snapshot: continue
        db.add(Recommendation(business_id=bid,kind=finding['action_id'],payload=finding,input_hash=snapshot))
    db.commit()
    return recommendations(db,bid)

def recommendations(db,bid):
    fingerprint=context_hash(db,bid)
    rows=db.scalars(select(Recommendation).where(Recommendation.business_id==bid).order_by(Recommendation.id.desc())).all()
    return [{'id':r.id,'business_id':bid,**r.payload,'selected':r.selected,'stale':r.input_hash!=fingerprint,'calculation_version':'recommendations-v2'} for r in rows]

def persist_estimates(db,bid,result):
    snapshot=context_hash(db,bid)
    for row in result['results']:
        if row.get('estimate'):
            latest=energy(db,bid)['latest']
            estimate=row['estimate']
            if latest and estimate.get('annual_energy_savings_kwh') is not None:
                calc=carbon_engine.calculate('grid_electricity',estimate['annual_energy_savings_kwh'],'kWh',latest['period'])
                estimate['annual_carbon_reduction_kg']=calc.kg_co2e if calc.status=='calculated' else None
                estimate['factor_snapshot']=calc.to_dict()
            record=Recommendation(business_id=bid,kind=row['action_id'],payload={**row,'input_snapshot':result.get('inputs')},input_hash=snapshot)
            db.add(record);db.flush();row['recommendation_id']=record.id
    db.commit()
    return result

def projects(db,bid):
    result=[]
    for row in recommendations(db,bid):
        estimate=row.get('estimate')
        if not row['selected'] or row['stale'] or not estimate: continue
        result.append({'equipment_type':row.get('equipment_type'),'project_id':f"recommendation-{row['id']}",'name':row['name'],'cost_inr':estimate.get('capex_inr'),
          'annual_savings_inr':estimate.get('annual_savings_inr'),'annual_energy_savings_kwh':estimate.get('annual_energy_savings_kwh'),
          'annual_carbon_reduction_kg':estimate.get('annual_carbon_reduction_kg'),'eligible':estimate.get('capex_inr') is not None and estimate.get('annual_savings_inr') is not None,
          'depends_on':[],'mutually_exclusive_with':[],'overlap_group':row.get('equipment_type') or 'review-shared-equipment',
          'evidence_status':'user_inputs_engineering_estimate','recommendation_id':row['id']})
    return result

def workflow(db,bid):
    business=db.get(Business,bid)
    def count(cls): return len(db.scalars(select(cls).where(cls.business_id==bid)).all())
    calculated=carbon_engine.emissions_summary(db,bid)
    statuses={'business':bool(business.manufacturing_process and business.production_unit),'documents':bool(db.scalar(select(Document.id).where(Document.business_id==bid,Document.status=='confirmed'))),
      'carbon':bool(calculated['rows']),'industrial':count(Production)>0 and bool(calculated['rows']),
      'recommendations':any(not r['stale'] for r in recommendations(db,bid)),
      'optimizer':any((p.result_payload or {}).get('status')=='optimal' and (p.result_payload or {}).get('selected') for p in db.scalars(select(InvestmentPlan).where(InvestmentPlan.business_id==bid))),
      'implementation':bool(db.scalar(select(Implementation.id).where(Implementation.business_id==bid,Implementation.status.in_(['implemented','awaiting_performance_evidence','evidence_available'])))),
      'passport':count(Passport)>0,'finance':count(FinanceAssessment)>0}
    return {'counts':{'current_recommendations':sum(not r['stale'] for r in recommendations(db,bid)), 'passports':count(Passport),'finance_assessments':count(FinanceAssessment)},'business_id':bid,'stages':[{'id':k,'complete':v} for k,v in statuses.items()],
       'next_stage':next((k for k,v in statuses.items() if not v),'overview'),
       'mode':'example' if db.scalar(select(ExampleWorkspace.id).where(ExampleWorkspace.business_id==bid)) else 'business',
       'finance_available_before_implementation':True}
