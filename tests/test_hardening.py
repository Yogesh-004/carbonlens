"""Hardening regressions. Generated documents are TEST-only, never ML inputs."""
import itertools
import pytest
from PIL import Image, ImageEnhance
from pydantic import ValidationError
from backend.models.schemas import OptimizerRequest, PassportRequest
from backend.engines import optimizer_engine, passport_engine, document_engine
from backend.engines.document_providers import extract
from backend.engines.industrial_nlu import parse_pages
from tools.make_test_documents import make
from tests.test_workflow import client, business

@pytest.mark.parametrize('angle', [90, 180, 270])
def test_rotated_actual_ocr(tmp_path, angle):
    make(tmp_path)
    with Image.open(tmp_path/'scanned-electricity.png') as source:
        source.rotate(angle, expand=True).save(tmp_path/'rotated.png')
    result = extract(tmp_path/'rotated.png')
    assert result['electricity_consumption_kwh'] == 2400
    assert result['evidence']['electricity_consumption_kwh']['value'] == 2400


def test_low_contrast_actual_ocr(tmp_path):
    make(tmp_path)
    with Image.open(tmp_path/'scanned-electricity.png') as source:
        ImageEnhance.Contrast(source).enhance(.3).save(tmp_path/'low.png')
    assert extract(tmp_path/'low.png')['electricity_consumption_kwh'] == 2400

@pytest.mark.parametrize('name,content', [('fake.png',b'not png'),('fake.pdf',b'<script>'),('bad.exe',b'MZ')])
def test_upload_signature_rejection(name, content):
    with pytest.raises(document_engine.DocumentError): document_engine.validate_upload(name,content)


def test_optimizer_net_savings_overlap_and_npv():
    projects = [dict(project_id='a',name='TEST a',cost_inr=100,annual_savings_inr=80,annual_maintenance_inr=70,overlap_group='motor'),
                dict(project_id='b',name='TEST b',cost_inr=100,annual_savings_inr=60,annual_maintenance_inr=10,overlap_group='motor',lifetime_years=3,discount_rate=.1),
                dict(project_id='c',name='TEST c',cost_inr=50,annual_savings_inr=20,depends_on=['b'])]
    payload=OptimizerRequest(budget_inr=250, projects=projects)
    result=optimizer_engine.optimize(payload)
    feasible=[]
    for bits in itertools.product([0,1],repeat=3):
        if bits[0]+bits[1]>1 or bits[2]>bits[1]: continue
        cost=sum(p['cost_inr']*b for p,b in zip(projects,bits))
        if cost<=250: feasible.append(sum((p['annual_savings_inr']-p.get('annual_maintenance_inr',0))*b for p,b in zip(projects,bits)))
    assert result['totals']['annual_net_savings_inr']==max(feasible)==70
    selected={r['project_id']:r for r in result['selected']}
    assert set(selected)=={'b','c'}
    assert selected['b']['financial_metrics']['npv_inr']==pytest.approx(-100+sum(50/1.1**year for year in range(1,4)))


def test_scenario_requires_documented_basis():
    with pytest.raises(ValidationError):
        OptimizerRequest(budget_inr=10,projects=[dict(project_id='a',name='TEST',cost_inr=1,savings_multiplier=1.2)])


def test_passport_lower_production_is_not_efficiency():
    result=passport_engine.generate(PassportRequest(intervention_name='TEST',baseline_period='2025-04',current_period='2025-05',baseline_energy_kwh=1000,current_energy_kwh=500,baseline_production=100,current_production=50,production_unit='kg'))
    assert result['production']['production_normalized_saving_kwh']==0
    assert 'No demonstrated improvement' in result['efficiency_interpretation']
    assert result['independently_verified_reduction_kg'] is None
    assert len(result['input_sha256'])==64


def test_calculation_history_and_business_isolation(client):
    bid=business(client)
    created=client.post('/api/emissions/calculate',json=dict(business_id=bid,activity_type='grid_electricity',quantity=1000,unit='kWh',period='2025-04')).json()
    aid=created['activity_id']
    assert client.put(f'/api/activities/{aid}',json={'quantity':800}).status_code==200
    history=client.get('/api/emissions/history',params={'business_id':bid,'activity_id':aid}).json()
    assert [r['quantity'] for r in history]==[1000,800]
    assert client.get('/api/emissions/history',params={'business_id':bid+1,'activity_id':aid}).status_code==404
    assert client.post('/api/emissions/calculate',json={'business_id':bid+1,'activity_id':aid}).status_code==404
    assert client.post('/api/emissions/calculate',json={'business_id':bid,'activity_id':aid,'persist':False}).status_code==200
    assert len(client.get('/api/emissions/history',params={'business_id':bid,'activity_id':aid}).json())==2
    summary=client.get('/api/emissions/summary',params={'business_id':bid}).json()
    assert len(summary['rows'])==1


def test_missing_field_evidence():
    result=parse_pages([{'page':1,'text':'TEST Electricity bill\nTotal Amount INR: 12,50,000.50'}])
    assert result['total_amount_inr']==1250000.5
    evidence=result['evidence']['electricity_consumption_kwh']
    assert evidence['value'] is None and evidence['validation_status']=='missing'


def test_multi_page_material_items():
    result=parse_pages([{'page':1,'text':'TEST Raw material invoice\nItem: Cotton yarn Qty: 1,200.5 kg'},
                        {'page':2,'text':'Item: Polyester yarn Qty: 400 kg'}])
    assert [r['quantity'] for r in result['line_items']]==[1200.5,400]
    assert result['material_quantity'] is None
    assert result['evidence']['line_items.1.quantity']['page']==2
    assert result['evidence']['line_items.1.quantity']['value']==400
