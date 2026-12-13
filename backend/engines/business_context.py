"""Business-owned orchestration. Snapshots and hashes prevent stale project transfer."""
import hashlib
import json
import re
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
    activities=db.scalars(select(Activity).where(Activity.business_id==bid,Activity.confirmed==True,Activity.activity_type=='grid_electricity').order_by(Activity.period,Activity.id)).all()
    documents={d.id:d for d in db.scalars(select(Document).where(Document.id.in_({a.document_id for a in activities if a.document_id}))).all()} if activities else {}
    for activity in activities:
        try: quantity=convert(activity.quantity,activity.unit,'kWh').value
        except ValueError: continue
        row=periods.setdefault(activity.period,{'period':activity.period,'electricity_kwh':0,'expenditure_inr':None,'activity_ids':[],'document_ids':[],'tariff':None,'production_quantity':None,'production_unit':None,'intensity':None})
        row['electricity_kwh']+=quantity
        row['activity_ids'].append(activity.id)
        if activity.amount_inr is not None: row['expenditure_inr']=(row['expenditure_inr'] or 0)+activity.amount_inr
        if activity.document_id:
            row['document_ids'].append(activity.document_id)
            document=documents.get(activity.document_id)
            if document is None: continue
            raw=document.raw_extraction or {}
            confirmed_tariff=(document.confirmed_values or {}).get('energy_tariff')
            if confirmed_tariff is not None:
                row['tariff']=confirmed_tariff
                row['tariff_verification_status']='confirmed_document_field'
                row['tariff_category']='user_provided'
            elif raw.get('energy_tariff') is not None:
                row['tariff']=raw.get('energy_tariff')
                row['tariff_verification_status']='extracted_unconfirmed'
                row['tariff_category']='extracted_unconfirmed'
            else:
                row['tariff']=None
                row['tariff_verification_status']='unavailable'
                row['tariff_category']='unavailable'
            row['tariff_source']=f'document:{document.id}'
            if activity.amount_inr is None and document.total_amount_inr is not None:
                row['expenditure_inr']=(row['expenditure_inr'] or 0)+document.total_amount_inr
            row['billing_period_start']=raw.get('billing_period_start')
            row['billing_period_end']=raw.get('billing_period_end')
    production_periods=set()
    for production in db.scalars(select(Production).where(Production.business_id==bid)):
        production_periods.add(production.period)
        if production.period in periods:
            row=periods[production.period]
            row.update(production_quantity=production.quantity,production_unit=production.unit,
                       production_record_id=production.id,operating_hours_recorded=production.operating_hours,
                       intensity=row['electricity_kwh']/production.quantity if production.quantity and production.quantity>0 else None)
    rows=[periods[p] for p in sorted(periods)]
    import statistics as _stats
    calculated=[]
    for row in rows:
        if row['intensity'] is not None:
            row['intensity_unit']=f"kWh/{row['production_unit']}"
            row['intensity_basis']='derived_from_confirmed_records'
            row['intensity_unavailable_reason']=None
            normalized=industrial_engine.normalize_production_quantity(row['production_quantity'],row['production_unit'])
            if normalized: calculated.append((row['electricity_kwh']/normalized[0],normalized[1],row['intensity_unit']))
        elif row['production_quantity'] is None:
            row['intensity_unit']=None;row['intensity_basis']=None;row['intensity_unavailable_reason']='production_missing'
        elif row['production_quantity']==0:
            row['intensity_unit']=None;row['intensity_basis']=None;row['intensity_unavailable_reason']='production_zero'
        else:
            row['intensity_unit']=None;row['intensity_basis']=None;row['intensity_unavailable_reason']='production_invalid'
    own_baseline={'available':False,'minimum_paired_periods':3,'paired_periods':len(calculated),
                  'reason':'Fewer than 3 period-matched calculated intensities, or mixed normalized production units; no own baseline is presented.'}
    if len(calculated)>=3 and len({unit for _v,unit,_iu in calculated})==1:
        own_baseline={'available':True,'median_intensity':_stats.median([v for v,_u,_iu in calculated]),
                      'intensity_unit':calculated[0][2],'paired_periods':len(calculated),
                      'basis':"Median of this business's own period-matched electricity intensities (derived); not an external benchmark."}
    data_coverage={'energy_periods':len(rows),'production_periods':len(production_periods),
                   'paired_periods':len(calculated),
                   'energy_only_periods':sorted(set(periods)-production_periods),
                   'production_only_periods':sorted(production_periods-set(periods)),
                   'fuel_energy_note':'Electricity intensity only; confirmed fuel activities are not converted or mixed into kWh intensity.'}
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
       'data_coverage':data_coverage,'own_baseline':own_baseline,
       'forecast':{'available':False,'status':'insufficient_data','message':'Forecast not available yet. Upload additional historical electricity records. The steel model cannot forecast this business from monthly bills.'},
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

def _provenance(value, unit, category, source, verification_status, last_updated=None,
                requires_review=False, **extra):
    entry = {
        'value': value,
        'unit': unit,
        'category': category,
        'source': source,
        'verification_status': verification_status,
        'last_updated': last_updated,
        'requires_review': requires_review,
    }
    entry.update(extra)
    return entry


def _spec_missing(value):
    return value is None or value == ''


_EQUIPMENT_SYNONYMS = {
    'lighting': {'lighting', 'light', 'lamp', 'lamps', 'led', 'lights'},
    'motor': {'motor', 'motors'},
    'compressor': {'compressor', 'compressors'},
    'pump': {'pump', 'pumps'},
    'fan': {'fan', 'fans', 'blower', 'blowers'},
    'boiler': {'boiler', 'boilers'},
    'stenter': {'stenter', 'stenters'},
    'distribution': {'distribution', 'panel', 'transformer', 'electrical'},
    'solar': {'solar', 'rooftop', 'roof', 'site'},
    'general': {'general'},
}


def _match_equipment(rows, equipment_type):
    if not equipment_type:
        return None
    target = str(equipment_type).strip().lower()
    synonyms = _EQUIPMENT_SYNONYMS.get(target.replace(' ', '_'), set())
    for row in rows:
        recorded = (row.equipment_type or '').strip().lower()
        tokens = set(re.split(r'[^a-z0-9]+', recorded)) - {''}
        if recorded == target or target in tokens or synonyms & tokens:
            return row
    return None


def resolve_recommendation_inputs(db, bid, payload):
    """Server-side pre-fill for recommendations, with field provenance.

    Only fills values the user left blank; user-entered values are never
    overwritten. Missing inputs stay missing (never zero). An extracted
    tariff that was never confirmed is returned as a review candidate and
    is NOT applied to savings calculations.
    """
    specs = dict(payload.existing_specs or {})
    provenance = {}
    prefilled = []

    equipment_rows = []
    confirmed_tariff = None
    extracted_tariff = None
    if bid is not None and db is not None:
        equipment_rows = db.scalars(
            select(Equipment).where(Equipment.business_id == bid).order_by(Equipment.id)
        ).all()
        documents = db.scalars(
            select(Document).where(
                Document.business_id == bid, Document.status == 'confirmed'
            ).order_by(Document.id)
        ).all()
        for document in documents:
            confirmed_value = (document.confirmed_values or {}).get('energy_tariff')
            if confirmed_value is not None:
                confirmed_tariff = (document, confirmed_value)
            elif (document.raw_extraction or {}).get('energy_tariff') is not None:
                extracted_tariff = (document, document.raw_extraction['energy_tariff'])

    matched = _match_equipment(equipment_rows, payload.equipment_type)
    target = (payload.equipment_type or '').strip().lower().replace(' ', '_')

    def _fill_spec(key, value, unit, source):
        specs[key] = value
        prefilled.append(key)

    if matched is not None:
        if matched.quantity is not None:
            provenance['equipment_quantity'] = _provenance(
                matched.quantity, 'unit', 'user_provided',
                f'persisted_equipment:{matched.id}.quantity',
                'persisted_equipment_record')
        if matched.rated_power_kw is not None:
            provenance['equipment_rated_power_kw'] = _provenance(
                matched.rated_power_kw, 'kW', 'user_provided',
                f'persisted_equipment:{matched.id}.rated_power_kw',
                'persisted_equipment_record')
        if matched.quantity is not None and _spec_missing(specs.get('quantity')):
            _fill_spec('quantity', matched.quantity, 'unit',
                       f'persisted_equipment:{matched.id}.quantity')
            provenance['quantity'] = _provenance(
                matched.quantity, 'unit', 'user_provided',
                f'persisted_equipment:{matched.id}.quantity',
                'persisted_equipment_record')
        if matched.rated_power_kw is not None:
            if target == 'lighting' and _spec_missing(specs.get('old_w')):
                old_w = matched.rated_power_kw * 1000
                _fill_spec('old_w', old_w, 'W',
                           f'persisted_equipment:{matched.id}.rated_power_kw converted kW to W')
                provenance['old_w'] = _provenance(
                    old_w, 'W', 'user_provided',
                    f'persisted_equipment:{matched.id}.rated_power_kw (kW x 1000)',
                    'persisted_equipment_record_unit_converted', requires_review=True)
            if target in {'motor', 'pump', 'fan'} and _spec_missing(specs.get('shaft_kw')):
                _fill_spec('shaft_kw', matched.rated_power_kw, 'kW',
                           f'persisted_equipment:{matched.id}.rated_power_kw')
                provenance['shaft_kw'] = _provenance(
                    matched.rated_power_kw, 'kW', 'user_provided',
                    f'persisted_equipment:{matched.id}.rated_power_kw',
                    'persisted_equipment_record', requires_review=True)
            if target in {'compressor', 'pump', 'fan', 'motor'} and _spec_missing(specs.get('before_kw')):
                _fill_spec('before_kw', matched.rated_power_kw, 'kW',
                           f'persisted_equipment:{matched.id}.rated_power_kw')
                provenance['before_kw'] = _provenance(
                    matched.rated_power_kw, 'kW', 'user_provided',
                    f'persisted_equipment:{matched.id}.rated_power_kw',
                    'persisted_equipment_record', requires_review=True)

    # --- Operating hours: explicit per-day / days / annual semantics ---
    per_day = payload.operating_hours_per_day
    per_day_source = 'request.operating_hours_per_day'
    if per_day is None and matched is not None and matched.operating_hours_per_day is not None:
        per_day = matched.operating_hours_per_day
        per_day_source = f'persisted_equipment:{matched.id}.operating_hours_per_day'
        prefilled.append('operating_hours_per_day')
    if per_day is not None:
        provenance['operating_hours_per_day'] = _provenance(
            per_day, 'h/day', 'user_provided', per_day_source,
            'user_provided_on_submit' if per_day_source.startswith('request.') else 'persisted_equipment_record')
    else:
        provenance['operating_hours_per_day'] = _provenance(
            None, 'h/day', 'unavailable', 'no persisted equipment record or request value',
            'unavailable')

    days = payload.operating_days_per_year
    if days is not None:
        provenance['operating_days_per_year'] = _provenance(
            days, 'days/year', 'user_provided', 'request.operating_days_per_year',
            'user_provided_on_submit')
    else:
        provenance['operating_days_per_year'] = _provenance(
            None, 'days/year', 'unavailable',
            'no operating-days record is persisted; supply operating_days_per_year or '
            'annual_operating_hours explicitly', 'unavailable')

    spec_annual = specs.get('annual_hours')
    try:
        spec_annual = float(spec_annual) if spec_annual not in (None, '') else None
    except (TypeError, ValueError):
        spec_annual = None
    derived_annual = per_day * days if (per_day is not None and days is not None) else None

    annual = None
    if payload.annual_operating_hours is not None:
        annual = payload.annual_operating_hours
        provenance['annual_operating_hours'] = _provenance(
            annual, 'h/year', 'user_provided', 'request.annual_operating_hours',
            'user_provided_on_submit')
    elif spec_annual is not None:
        annual = spec_annual
        provenance['annual_operating_hours'] = _provenance(
            annual, 'h/year', 'user_provided', 'existing_specs.annual_hours',
            'user_provided_on_submit')
    elif derived_annual is not None:
        annual = derived_annual
        prefilled.append('annual_operating_hours')
        provenance['annual_operating_hours'] = _provenance(
            annual, 'h/year', 'engineering_estimate',
            'operating_hours_per_day x operating_days_per_year',
            'derived_from_user_inputs', requires_review=True,
            formula=f'{per_day:g} h/day x {days:g} days/year')
    else:
        missing = []
        if per_day is None:
            missing.append('operating_hours_per_day')
        if days is None:
            missing.append('operating_days_per_year')
        provenance['annual_operating_hours'] = _provenance(
            None, 'h/year', 'unavailable',
            'annual hours cannot be derived from available inputs', 'unavailable',
            missing_inputs=missing)

    # --- Tariff: user -> confirmed document field -> extracted candidate ---
    tariff = None
    spec_tariff = specs.get('tariff_inr_per_kwh')
    try:
        spec_tariff = float(spec_tariff) if spec_tariff not in (None, '') else None
    except (TypeError, ValueError):
        spec_tariff = None
    if payload.electricity_tariff_inr_per_kwh is not None:
        tariff = payload.electricity_tariff_inr_per_kwh
        provenance['electricity_tariff_inr_per_kwh'] = _provenance(
            tariff, 'INR/kWh', 'user_provided', 'request.electricity_tariff_inr_per_kwh',
            'user_provided_on_submit')
    elif spec_tariff is not None:
        tariff = spec_tariff
        provenance['electricity_tariff_inr_per_kwh'] = _provenance(
            tariff, 'INR/kWh', 'user_provided', 'existing_specs.tariff_inr_per_kwh',
            'user_provided_on_submit')
    elif confirmed_tariff is not None:
        document, tariff = confirmed_tariff
        prefilled.append('electricity_tariff_inr_per_kwh')
        provenance['electricity_tariff_inr_per_kwh'] = _provenance(
            tariff, 'INR/kWh', 'user_provided',
            f'document:{document.id}.confirmed_values.energy_tariff',
            'confirmed_document_field',
            last_updated=(document.confirmed_values or {}).get('confirmed_at'))
    elif extracted_tariff is not None:
        document, candidate = extracted_tariff
        provenance['electricity_tariff_inr_per_kwh'] = _provenance(
            None, 'INR/kWh', 'extracted_unconfirmed',
            f'document:{document.id}.raw_extraction.energy_tariff',
            'extracted_tariff_requires_review', requires_review=True,
            candidate_value=candidate, applied=False)
    else:
        provenance['electricity_tariff_inr_per_kwh'] = _provenance(
            None, 'INR/kWh', 'unavailable',
            'no tariff supplied and no confirmed document tariff found', 'unavailable')

    return {
        'specs': specs,
        'tariff': tariff,
        'annual_operating_hours': annual,
        'operating_hours_per_day': per_day,
        'operating_days_per_year': days,
        'equipment_id': matched.id if matched is not None else None,
        'prefilled_fields': prefilled,
        'provenance': provenance,
    }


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
    missing={
      'business':[label for label,ok in (('manufacturing process',bool(business.manufacturing_process)),('production unit',bool(business.production_unit))) if not ok],
      'documents':[] if statuses['documents'] else ['a confirmed document (or a manual activity)'],
      'carbon':[] if statuses['carbon'] else ['a confirmed activity with a verified factor'],
      'industrial':([] if statuses['industrial'] else (([] if count(Production)>0 else ['matched production records'])+([] if calculated['rows'] else ['confirmed electricity records']))),
      'recommendations':[] if statuses['recommendations'] else ['fresh recommendations from your latest confirmed records'],
      'optimizer':[] if statuses['optimizer'] else ['an optimal saved investment plan'],
      'implementation':[] if statuses['implementation'] else ['an investment plan marked as implemented'],
      'passport':[] if statuses['passport'] else ['a generated carbon passport'],
      'finance':[] if statuses['finance'] else ['a finance readiness check'],
    }
    next_stage=next((k for k,v in statuses.items() if not v),'overview')
    evidence_linked_passports=sum(1 for p in db.scalars(select(Passport).where(Passport.business_id==bid)).all() if (p.payload or {}).get('implementation_id'))
    return {'counts':{'current_recommendations':sum(not r['stale'] for r in recommendations(db,bid)), 'passports':count(Passport),'passport_evidence_linked':evidence_linked_passports,'finance_assessments':count(FinanceAssessment)},'business_id':bid,'stages':[{'id':k,'complete':v,'missing':missing[k]} for k,v in statuses.items()],
       'next_stage':next_stage,
       'next_action':({'stage':next_stage,'label':next_stage.replace('_',' '),'reason':(missing.get(next_stage)[0] if missing.get(next_stage) else 'All modules have saved evidence')} if next_stage!='overview' else {'stage':'overview','label':'overview','reason':'All modules have saved evidence'}),
       'mode':'example' if db.scalar(select(ExampleWorkspace.id).where(ExampleWorkspace.business_id==bid)) else 'business',
       'finance_available_before_implementation':True}
