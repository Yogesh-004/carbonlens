"""Isolated integration records are test fixtures, never model training data."""
import io
import json
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from backend.database import Base, get_db
from backend.main import app
from backend.seed import seed_factors
from backend.engines import carbon_engine, document_engine
from backend.models.database_models import Document


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        seed_factors(db)
    def override():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db] = override
    monkeypatch.setattr(document_engine, 'UPLOAD_DIR', tmp_path)
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def business(client):
    response = client.post('/api/businesses', json={'name': 'Integration fixture', 'sector': 'Textile',
        'location': 'Indore', 'manufacturing_process': 'spinning', 'production_unit': 'kg'})
    assert response.status_code == 201, response.text
    return response.json()['id']


def test_actual_factor_arithmetic():
    electricity = carbon_engine.calculate('electricity', 1000, 'kWh', '2025-05')
    assert electricity.kg_co2e == pytest.approx(675)
    lpg = carbon_engine.calculate('lpg', 100, 'kg', '2025-05')
    assert lpg.status == 'calculated'
    assert lpg.normalized_quantity == pytest.approx(100 * 47.3 / 1e6)
    assert lpg.emissions[0]['kg_gas'] == pytest.approx(100 * 47.3 / 1e6 * 63100)
    assert carbon_engine.calculate('diesel', 100, 'L', '2025-05').block_code == 'density_required'
    assert carbon_engine.calculate('electricity', 100, 'kWh', '2099-05').status == 'blocked'


def test_gemini_transport_and_redacted_failure(tmp_path, monkeypatch):
    import httpx
    path = tmp_path / 'bill.pdf'
    path.write_bytes(b'%PDF-contract-test')
    monkeypatch.setattr(document_engine, 'GEMINI_API_KEY', 'test-only-placeholder')
    def response(url, **kwargs):
        assert 'key=' not in url
        assert kwargs['json']['contents'][0]['parts'][1]['inline_data']['mime_type'] == 'application/pdf'
        return httpx.Response(200, request=httpx.Request('POST', url), json={'candidates': [{
            'content': {'parts': [{'text': json.dumps({'document_type': 'electricity_bill', 'line_items': [
                {'activity_type': 'grid_electricity', 'quantity': '1,200', 'unit': 'kWh'}]})}]}}]})
    monkeypatch.setattr(httpx, 'post', response)
    assert document_engine.extract_with_gemini(path, '.pdf')['line_items'][0]['quantity'] == 1200
    def failure(*args, **kwargs):
        raise RuntimeError('test-only-placeholder')
    monkeypatch.setattr(httpx, 'post', failure)
    with pytest.raises(document_engine.DocumentError) as caught:
        document_engine.extract_with_gemini(path, '.pdf')
    assert 'test-only-placeholder' not in str(caught.value)


def test_sqlite_flow_passport_pdf_finance(client):
    bid = business(client)
    for period, quantity in [('2025-04', 1000), ('2025-05', 800)]:
        result = client.post('/api/activities/manual', json={'business_id': bid, 'period': period,
            'activity_type': 'grid_electricity', 'quantity': quantity, 'unit': 'kWh'})
        assert result.status_code == 201, result.text
        assert result.json()['validation_status'] == 'calculated'
    evidence = client.get(f'/api/businesses/{bid}/evidence').json()
    assert [r['electricity_kwh'] for r in evidence['periods']] == [1000, 800]
    summary = client.get(f'/api/emissions/summary?business_id={bid}')
    assert summary.status_code == 200
    generated = client.post('/api/passport/generate', json={
        'business_id': bid, 'intervention_name': 'Motor <replacement> & controls',
        'baseline_period': '2025-04', 'current_period': '2025-05',
        'baseline_energy_kwh': 1000, 'current_energy_kwh': 800,
        'electricity_tariff_inr_per_kwh': 8,
        'document_references': ['activity:1', 'activity:2']})
    assert generated.status_code == 201, generated.text
    record = generated.json()
    assert record['emissions']['avoided']['kg_co2e'] == pytest.approx(135)
    assert record['financial']['period_savings_inr'] == 1600
    pdf = client.get(f"/api/passport/{record['passport_id']}/pdf")
    assert pdf.status_code == 200, pdf.text[:200] if pdf.status_code != 200 else ''
    assert pdf.content.startswith(b'%PDF')
    from pypdf import PdfReader
    text = '\n'.join(p.extract_text() for p in PdfReader(io.BytesIO(pdf.content)).pages)
    assert 'Motor <replacement> & controls' in text
    assert 'activity:1' in text
    assert len(client.get(f'/api/businesses/{bid}/evidence').json()['passports']) == 1
    finance = client.post('/api/finance/check', json={'business_id': bid})
    assert finance.status_code == 200
    assert 'Equipment quotation' in finance.json()['missing_documents']


def test_manual_document_confirmation_and_duplicate_guard(client, monkeypatch):
    bid = business(client)
    uploaded = client.post('/api/documents/upload', data={'business_id': str(bid)},
        files={'file': ('bill.pdf', b'%PDF-test-fixture', 'application/pdf')})
    assert uploaded.status_code == 201
    did = uploaded.json()['id']
    monkeypatch.setattr(document_engine, 'GEMINI_API_KEY', '')
    assert client.post('/api/documents/extract', json={'document_id': did, 'provider': 'gemini'}).status_code == 503
    payload = {'document_id': did, 'period': '2025-05', 'confirmed': True,
        'line_items': [{'activity_type': 'grid_electricity', 'quantity': 123, 'unit': 'kWh'}]}
    assert client.post('/api/documents/confirm', json={**payload, 'confirmed': False}).status_code == 422
    assert client.post('/api/documents/confirm', json=payload).status_code == 200
    assert client.post('/api/documents/extract', json={'document_id': did}).status_code == 409
    assert client.post('/api/documents/confirm', json=payload).status_code == 409
    assert len(client.get(f'/api/activities?business_id={bid}').json()) == 1


def test_case_optimizer_and_invalid_motor(client):
    cases = client.get('/api/actions').json()['reference_projects']
    assert cases
    projects = [{**p, 'annual_energy_savings_kwh': p['annual_energy_savings'] if p['energy_unit'] == 'electricity_kWh' else None}
                for p in cases if p['eligible']]
    response = client.post('/api/optimizer', json={'budget_inr': 500000, 'projects': projects})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['status'] == 'optimal'
    assert result['totals']['investment_inr'] <= 500000
    assert result['selected']
    invalid = client.post('/api/optimizer', json={'budget_inr': 500000, 'projects': [projects[0], projects[0]]})
    assert invalid.status_code == 422
    motor = client.post('/api/recommendations', json={'equipment_type': 'motor', 'annual_operating_hours': 1000,
        'existing_specs': {'shaft_kw': 5, 'old_efficiency': 0, 'new_efficiency': 0.9}})
    assert motor.status_code == 200
    assert next(r for r in motor.json()['results'] if r['action_id'] == 'MOTOR')['estimate'] is None


def test_production_confirmation_does_not_invent_energy(client):
    bid=business(client)
    from reportlab.pdfgen import canvas
    data=io.BytesIO()
    document=canvas.Canvas(data)
    for i,line in enumerate(['TEST Production Record','Invoice Number: TEST-PROD','Billing Period: 2025-06','Production Quantity: 850 kg']):
        document.drawString(40,800-i*30,line)
    document.save()
    uploaded=client.post('/api/documents/upload',data={'business_id':bid},files={'file':('production.pdf',data.getvalue(),'application/pdf')})
    did=uploaded.json()['id']
    extracted=client.post('/api/documents/extract',json={'document_id':did}).json()
    assert extracted['validation']['valid']
    assert extracted['extraction']['production_quantity']==850
    confirmed=client.post('/api/documents/confirm',json={'document_id':did,'document_type':'production_record',
        'period':'2025-06','production_quantity':850,'production_unit':'kg'})
    assert confirmed.status_code==200,confirmed.text
    assert confirmed.json()['production_id']
    assert client.get(f'/api/activities?business_id={bid}').json()==[]
    assert client.get(f'/api/production/{bid}').json()[0]['quantity']==850
