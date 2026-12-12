"""Integrated journey tests use isolated SQLite and actual local model inference."""
import io
import pytest
from tests.test_workflow import client, business
from backend.engines.document_providers import extract
from backend.engines.tinyllama_engine import status
from tools.make_test_documents import make

@pytest.mark.parametrize('name,expected',[('electricity-1200.pdf',1200),('electricity-2400.pdf',2400),('scanned-electricity.png',2400)])
def test_actual_tinyllama_inference(tmp_path,name,expected):
    assert status()['available'], 'Actual TinyLlama integration requires the installed local model.'
    folder=make(tmp_path)
    result=extract(folder/name,'tinyllama')
    assert result['llm']['inference_executed'] is True
    assert result['provider']=='tinyllama_validated'
    assert 'electricity_consumption_kwh' in result['llm']['accepted_fields']
    assert result['electricity_consumption_kwh']==expected
    assert result['evidence']['electricity_consumption_kwh']['method']=='tinyllama_schema_output_validated_by_context_rule'


def example_bill(client,bid,period):
    content=client.get(f'/api/examples/{bid}/document/{period}').content
    uploaded=client.post('/api/documents/upload',data={'business_id':bid},files={'file':(f'{period}.pdf',content,'application/pdf')})
    assert uploaded.status_code==201
    did=uploaded.json()['id']
    output=client.post('/api/documents/extract',json={'document_id':did,'provider':'local'}).json()['extraction']
    result=client.post('/api/documents/confirm',json={'document_id':did,'document_type':output['document_type'],'period':period,'line_items':output['line_items'],'confirmed':True})
    assert result.status_code==200,result.text
    return result.json()['activity_ids'][0]


def test_connected_example_and_staleness(client):
    bid=client.post('/api/examples/initialize').json()['business_id']
    assert client.get(f'/api/businesses/{bid}/workflow').json()['mode']=='example'
    aid=example_bill(client,bid,'2025-04');example_bill(client,bid,'2025-06')
    for period in ['2025-04','2025-06']:
        assert client.post('/api/production',json={'business_id':bid,'period':period,'quantity':400,'unit':'kg'}).status_code==201
    energy=client.get(f'/api/businesses/{bid}/energy').json()
    assert energy['comparison']['change_kwh']==-600
    assert energy['latest']['intensity']==4.5
    assert energy['forecast']['available'] is False
    assert client.post(f'/api/businesses/{bid}/analyze').json()
    request={'business_id':bid,'industry':'textile','process':'knitting','equipment_type':'lighting','annual_operating_hours':2000,'electricity_tariff_inr_per_kwh':8,'existing_specs':{'quantity':10,'old_w':60,'new_w':9,'investment_cost_inr':10000}}
    response=client.post('/api/recommendations',json=request).json()
    ready=next(r for r in response['results'] if r.get('recommendation_id'))
    rid=ready['recommendation_id']
    assert ready['estimate']['annual_energy_savings_kwh']==1020
    assert client.post(f'/api/businesses/{bid}/recommendations/{rid}/select').status_code==200
    projects=client.get(f'/api/businesses/{bid}/investment-options').json()
    plan=client.post('/api/optimizer',json={'business_id':bid,'budget_inr':50000,'projects':projects}).json()
    assert plan['totals']['investment_inr']==10000
    finance=client.get(f'/api/businesses/{bid}/finance-context').json()['result']
    assert 'Proposed improvement project' in finance['available_documents']
    implementation=client.post(f'/api/businesses/{bid}/implementations',json={'plan_id':plan['plan_id'],'status':'implemented','implementation_date':'2025-05-15','actual_cost_inr':10000,'intervention_confirmed':True,'simulated':True}).json()
    prefill=client.get(f'/api/businesses/{bid}/passport-prefill',params={'implementation_id':implementation['id'],'baseline_period':'2025-04','current_period':'2025-06'})
    assert prefill.status_code==200,prefill.text
    assert prefill.json()['equipment']=='lighting'
    passport=client.post('/api/passport/generate',json=prefill.json()).json()
    assert passport['energy']['absolute_change_kwh']==-600
    assert passport['production']['production_normalized_saving_kwh']==600
    assert passport['data_mode']=='EXAMPLE / SIMULATED'
    assert len(passport['document_hashes'])==2
    from pypdf import PdfReader
    pdf=client.get('/api/passport/'+passport['passport_id']+'/pdf')
    text='\n'.join(p.extract_text() for p in PdfReader(io.BytesIO(pdf.content)).pages)
    assert 'EXAMPLE / SIMULATED' in text
    client.put(f'/api/activities/{aid}',json={'quantity':2200})
    stale=client.get(f'/api/businesses/{bid}/recommendations').json()
    assert all(r['stale'] for r in stale)
    assert client.get(f'/api/businesses/{bid}/investment-options').json()==[]
    assert client.post('/api/optimizer',json={'business_id':bid,'budget_inr':50000,'projects':projects}).status_code==409
    other=business(client)
    assert client.get(f'/api/businesses/{other}/implementations').json()==[]
    assert client.post(f'/api/examples/{other}/reset').status_code==403
    assert client.post(f'/api/businesses/{other}/recommendations/{rid}/select').status_code==404
    assert client.get(f'/api/businesses/{bid}/workflow').json()['stages'][6]['complete'] is True


def test_implementation_requires_actual_confirmation(client):
    bid=business(client)
    result=client.post(f'/api/businesses/{bid}/implementations',json={'plan_id':1,'status':'implemented'})
    assert result.status_code==422


def test_workflow_does_not_complete_on_page_visit(client):
    bid=business(client)
    client.get(f'/api/businesses/{bid}/energy')
    workflow=client.get(f'/api/businesses/{bid}/workflow').json()
    assert not next(s for s in workflow['stages'] if s['id']=='industrial')['complete']
    assert client.get(f'/api/businesses/{bid}/energy').json()['latest'] is None


def test_example_records_cannot_train_models(client):
    bid=client.post('/api/examples/initialize').json()['business_id']
    result=client.post('/api/analytics/baseline',params={'business_id':bid}).json()
    assert result['status']=='example_training_prohibited'


def test_unknown_project_emissions_are_not_zero():
    from backend.models.schemas import OptimizerRequest
    from backend.engines.optimizer_engine import optimize
    result=optimize(OptimizerRequest(budget_inr=100,projects=[{'project_id':'TEST','name':'TEST','cost_inr':50,'annual_savings_inr':100}]))
    assert result['totals']['annual_carbon_reduction_kg'] is None
    assert result['totals']['annual_energy_savings_kwh'] is None
