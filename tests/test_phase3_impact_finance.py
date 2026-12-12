"""Phase 3 regressions: Carbon Passport evidence, impact comparison,
investment lifecycle, finance readiness and PDF integrity.

All business records are isolated fixtures; nothing here trains models or
touches the live database.
"""
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.database import Base, get_db
from backend.engines import passport_engine
from backend.main import app
from backend.models.schemas import PassportRequest
from backend.seed import seed_factors
from tests.test_workflow import client, business


def _activity(client, bid, period, quantity=1000, unit='kWh', activity_type='grid_electricity'):
    r = client.post('/api/activities/manual', json={
        'business_id': bid, 'activity_type': activity_type,
        'quantity': quantity, 'unit': unit, 'period': period})
    assert r.status_code == 201, r.text
    return r.json()


def _production(client, bid, period, quantity=400, unit='kg'):
    r = client.post('/api/production', json={
        'business_id': bid, 'period': period, 'quantity': quantity, 'unit': unit})
    assert r.status_code == 201, r.text
    return r


def _passport_payload(bid, **over):
    payload = {
        'business_id': bid, 'intervention_name': 'TEST LED retrofit',
        'baseline_period': '2025-04', 'current_period': '2025-05',
        'baseline_energy_kwh': 2000, 'current_energy_kwh': 1000,
        'baseline_production': 400, 'current_production': 500,
        'production_unit': 'kg', 'electricity_tariff_inr_per_kwh': 8,
        'document_references': [],
    }
    payload.update(over)
    return payload


def _text(pdf_bytes):
    return '\n'.join(p.extract_text() or '' for p in PdfReader(io.BytesIO(pdf_bytes)).pages)


# ---------------------------------------------------------------------------
# Passport evidence enrichment
# ---------------------------------------------------------------------------

def test_passport_scope_labels_coverage_and_traceability(client):
    bid = business(client)
    grid = _activity(client, bid, '2025-04', 1000)
    _activity(client, bid, '2025-04', 100, 'kg', 'diesel')
    blocked = _activity(client, bid, '2025-04', 10, 'kg', 'cotton_fibre')

    record = client.post('/api/passport/generate', json=_passport_payload(
        bid, document_references=[f"activity:{grid['id']}"])).json()
    accounting = record['carbon_accounting']
    labels = {d['scope_label']: d['emissions_label'] for d in accounting['by_scope_detail']}
    assert labels['Scope 2'] == 'CO2'
    assert labels['Scope 1'] == 'CO2e'
    assert accounting['coverage']['blocked'] == 1  # cotton_fibre excluded, not zero-filled
    assert any(b['activity_id'] == blocked['id'] for b in accounting['blocked_activities'])
    assert record['business_profile']['production_unit'] == 'kg'
    assert record['business_profile']['msme_registration_recorded'] is False
    assert record['energy_production']['baseline']['electricity_kwh'] == pytest.approx(1000)
    assert record['evidence_provenance'][0]['status'] == 'verified_business_record'
    assert record['classification']['independently_verified'] is False
    assert 'Not independently verified' in ' '.join(record['limitations'])
    assert record['finance_readiness_summary']['completeness_percent'] >= 0
    assert 'not a loan approval probability' in record['finance_readiness_summary']['note'].lower()


def test_passport_rejects_cross_business_references(client):
    bid = business(client)
    other = business(client)
    foreign = _activity(client, other, '2025-04', 100)
    response = client.post('/api/passport/generate', json=_passport_payload(
        bid, document_references=[f"activity:{foreign['id']}"]))
    assert response.status_code == 422
    assert 'cross_business_reference' in response.text


def test_passport_without_stored_periods_marks_unavailable(client):
    bid = business(client)
    record = client.post('/api/passport/generate', json=_passport_payload(bid)).json()
    assert record['energy_production']['baseline']['available'] is False
    assert record['carbon_accounting']['coverage']['activities'] == 0
    assert record['emissions']['direction'] == 'reduction'
    assert record['emissions']['absolute_reduction_kg'] == pytest.approx(675)


def test_passport_increase_is_signed_not_clamped():
    result = passport_engine.generate(PassportRequest(
        intervention_name='TEST', baseline_period='2025-04', current_period='2025-05',
        baseline_energy_kwh=1000, current_energy_kwh=1500))
    assert result['emissions']['direction'] == 'increase'
    assert result['emissions']['signed_change_kg_co2'] == pytest.approx(337.5)
    assert result['emissions']['absolute_reduction_kg'] == pytest.approx(-337.5)
    assert not result['emissions']['avoided']  # no fake "avoided" on an increase


def test_passport_zero_baseline_percent_is_null():
    result = passport_engine.generate(PassportRequest(
        intervention_name='TEST', baseline_period='2025-04', current_period='2025-05',
        baseline_energy_kwh=0, current_energy_kwh=500))
    assert result['energy']['percent_change'] is None


def test_pdf_is_valid_large_and_matches_calculations():
    record = passport_engine.generate(PassportRequest(
        intervention_name='TEST long intervention ' * 8,
        baseline_period='2025-04', current_period='2025-05',
        baseline_energy_kwh=2400, current_energy_kwh=1200,
        baseline_production=400, current_production=400, production_unit='kg',
        document_references=['TEST generated bills']),
        business_name='A very long business name that must wrap without clipping in the PDF table cell')
    record['limitations'] += [f'Extra limitation {i} with enough text to force pagination in the report body.' for i in range(30)]
    pdf = passport_engine.build_pdf(record)
    assert pdf[:4] == b'%PDF'
    text = _text(pdf)
    pages = PdfReader(io.BytesIO(pdf)).pages
    assert len(pages) >= 2
    assert 'Page 1' in text and f'Page {len(pages)}' in text
    assert record['business']['name'] in ' '.join(text.split())
    assert record['passport_id'] in text
    assert f"{record['energy']['baseline_kwh']:,.2f}" in text
    assert f"{record['emissions']['avoided']['kg_co2e']:,.2f}" in text
    assert 'Not independently verified' in text
    assert 'Carbon & Sustainability Performance Passport' in text
    assert 'certificate' not in text.lower().replace('not a certificate', '')


# ---------------------------------------------------------------------------
# Impact comparison
# ---------------------------------------------------------------------------

def _impact(client, bid, **params):
    r = client.get(f'/api/businesses/{bid}/impact', params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_valid_baseline_vs_actual_comparison(client):
    bid = business(client)
    _activity(client, bid, '2025-04', 2000); _production(client, bid, '2025-04', 400)
    _activity(client, bid, '2025-05', 1000); _production(client, bid, '2025-05', 500)

    body = _impact(client, bid, baseline_period='2025-04', current_period='2025-05')
    assert body['status'] == 'comparable'
    assert body['impact']['absolute_reduction_kg'] == pytest.approx(675)
    assert body['impact']['percent_reduction'] == pytest.approx(50)
    assert body['impact']['direction'] == 'reduction'
    assert body['baseline']['emissions_by_scope'][0]['emissions_label'] == 'CO2'
    # Intensity improvement reported separately: 5.0 -> 2.0 kWh/kg = 60% reduction.
    assert body['intensity_impact']['intensity_reduction_percent'] == pytest.approx(60)
    assert body['intensity_impact']['production_normalized_saving_kwh'] == pytest.approx(1500)
    assert body['baseline']['activity_evidence'][0]['factor_ids']
    assert body['independently_verified'] is False


def test_negative_reduction_is_an_honest_increase(client):
    bid = business(client)
    _activity(client, bid, '2025-04', 1000); _production(client, bid, '2025-04', 400)
    _activity(client, bid, '2025-05', 2000); _production(client, bid, '2025-05', 400)
    body = _impact(client, bid, baseline_period='2025-04', current_period='2025-05')
    assert body['impact']['direction'] == 'increase'
    assert body['impact']['absolute_reduction_kg'] == pytest.approx(-675)
    assert body['impact']['percent_reduction'] == pytest.approx(-100)


def test_mismatched_and_missing_periods_do_not_claim_reduction(client):
    bid = business(client)
    _activity(client, bid, '2025-04', 2000)  # baseline: no production
    _activity(client, bid, '2025-05', 1000); _production(client, bid, '2025-05', 500)
    body = _impact(client, bid, baseline_period='2025-04', current_period='2025-05')
    assert body['status'] == 'partial'  # emissions comparable, intensity not
    assert body['intensity_comparable'] is False
    assert body['intensity_impact']['intensity_reduction_percent'] is None
    assert any(r['code'] == 'baseline_production_missing' for r in body['reasons'])

    missing = _impact(client, bid, baseline_period='2025-04', current_period='2025-09')
    assert missing['status'] == 'incomparable'
    assert missing['impact']['absolute_reduction_kg'] is None
    assert any(r['code'] == 'current_energy_missing' for r in missing['reasons'])


def test_production_unit_normalization_and_dimension_mismatch(client):
    bid = business(client)
    _activity(client, bid, '2025-04', 2000); _production(client, bid, '2025-04', 400, 'kg')
    _activity(client, bid, '2025-05', 1000); _production(client, bid, '2025-05', 0.5, 'tonne')
    body = _impact(client, bid, baseline_period='2025-04', current_period='2025-05')
    assert body['intensity_comparable'] is True
    assert body['current']['production']['normalized_quantity'] == pytest.approx(500)
    assert body['intensity_impact']['production_normalized_saving_kwh'] == pytest.approx(1500)

    bid2 = business(client)
    _activity(client, bid2, '2025-04', 2000); _production(client, bid2, '2025-04', 400, 'kg')
    _activity(client, bid2, '2025-05', 1000); _production(client, bid2, '2025-05', 500, 'litre')
    body2 = _impact(client, bid2, baseline_period='2025-04', current_period='2025-05')
    assert body2['intensity_comparable'] is False
    assert any(r['code'] == 'production_units_incomparable' for r in body2['reasons'])


def test_impact_validation_and_cross_business_implementation(client):
    bid = business(client)
    other = business(client)
    assert client.get(f'/api/businesses/{bid}/impact', params={
        'baseline_period': '2025-13', 'current_period': '2025-05'}).status_code == 422
    assert client.get('/api/businesses/999999/impact', params={
        'baseline_period': '2025-04', 'current_period': '2025-05'}).status_code == 404
    assert client.get(f'/api/businesses/{bid}/impact', params={
        'baseline_period': '2025-04', 'current_period': '2025-05',
        'implementation_id': 999999}).status_code == 404
    reversed_body = _impact(client, bid, baseline_period='2025-05', current_period='2025-04')
    assert reversed_body['status'] == 'incomparable'
    assert any(r['code'] == 'period_order' for r in reversed_body['reasons'])


# ---------------------------------------------------------------------------
# Investment lifecycle
# ---------------------------------------------------------------------------

def _plan(client, bid):
    r = client.post('/api/optimizer', json={
        'business_id': bid, 'budget_inr': 50000,
        'projects': [{'project_id': 'TEST-LED', 'name': 'TEST LED retrofit',
                      'cost_inr': 10000, 'annual_savings_inr': 8000,
                      'annual_energy_savings_kwh': 1000,
                      'annual_carbon_reduction_kg': 675, 'eligible': True}]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body['status'] == 'optimal' and body.get('plan_id')
    return body


def test_lifecycle_selected_approved_in_progress_and_missing_costs(client):
    bid = business(client)
    plan = _plan(client, bid)
    impl = client.post(f'/api/businesses/{bid}/implementations', json={
        'plan_id': plan['plan_id'], 'status': 'implementation_in_progress',
        'implementation_date': '2025-05-10'})
    assert impl.status_code == 200, impl.text

    tracking = client.get(f'/api/businesses/{bid}/investment-tracking').json()
    project = next(i for i in tracking['items'] if i['source_type'] == 'plan_project')
    assert project['lifecycle_status'] == 'implementation_in_progress'
    entry = next(i for i in tracking['items'] if i['source_type'] == 'implementation')
    assert entry['lifecycle_status'] == 'implementation_in_progress'
    assert entry['actual_cost_inr'] is None  # missing evidence stays null
    assert entry['measured_energy_saving_kwh'] is None
    assert entry['expected_annual_carbon_reduction_kg'] == pytest.approx(675)

    listed = client.get(f'/api/businesses/{bid}/implementations').json()
    assert listed[0]['lifecycle_status'] == 'implementation_in_progress'
    assert listed[0]['status'] == 'implementation_in_progress'

    # Approved is a distinct, explicit status — not implied by selection.
    approved = client.post(f'/api/businesses/{bid}/implementations', json={
        'plan_id': plan['plan_id'], 'status': 'approved_by_business'})
    assert approved.status_code == 200, approved.text
    tracking2 = client.get(f'/api/businesses/{bid}/investment-tracking').json()
    entry2 = next(i for i in tracking2['items'] if i['source_type'] == 'implementation')
    assert entry2['lifecycle_status'] == 'approved_by_business'


def test_implemented_to_impact_measured_linkage(client):
    bid = business(client)
    _activity(client, bid, '2025-04', 2400); _production(client, bid, '2025-04', 400)
    _activity(client, bid, '2025-06', 1800); _production(client, bid, '2025-06', 400)
    plan = _plan(client, bid)
    impl = client.post(f'/api/businesses/{bid}/implementations', json={
        'plan_id': plan['plan_id'], 'status': 'awaiting_performance_evidence',
        'implementation_date': '2025-05-15', 'intervention_confirmed': True}).json()

    tracking = client.get(f'/api/businesses/{bid}/investment-tracking').json()
    awaiting = next(i for i in tracking['items'] if i['source_type'] == 'implementation')
    assert awaiting['lifecycle_status'] == 'impact_unavailable'
    assert awaiting['measured_energy_saving_kwh'] is None

    same_impl = client.post(f'/api/businesses/{bid}/implementations', json={
        'plan_id': plan['plan_id'], 'status': 'evidence_available',
        'implementation_date': '2025-05-15', 'intervention_confirmed': True,
        'evidence_references': ['activity evidence recorded']})
    assert same_impl.status_code == 200, same_impl.text

    prefill = client.get(f'/api/businesses/{bid}/passport-prefill', params={
        'implementation_id': impl['id'], 'baseline_period': '2025-04',
        'current_period': '2025-06'})
    assert prefill.status_code == 200, prefill.text
    passport = client.post('/api/passport/generate', json=prefill.json())
    assert passport.status_code == 201, passport.text

    tracking2 = client.get(f'/api/businesses/{bid}/investment-tracking').json()
    measured = next(i for i in tracking2['items'] if i['source_type'] == 'implementation')
    assert measured['lifecycle_status'] == 'impact_measured'
    assert measured['measured_energy_saving_kwh'] == pytest.approx(600)
    assert measured['linked_passport_ids'] == [passport.json()['passport_id']]

    impact = _impact(client, bid, baseline_period='2025-04', current_period='2025-06',
                     implementation_id=impl['id'])
    assert impact['implementation']['estimated_annual_carbon_reduction_kg'] == pytest.approx(675)
    assert impact['estimated_vs_measured']['measured_period_energy_saving_kwh'] == pytest.approx(600)


def test_recommendation_lifecycle_and_historical_preservation(client):
    bid = business(client)
    _activity(client, bid, '2025-04', 2400)
    response = client.post('/api/recommendations', json={
        'business_id': bid, 'equipment_type': 'lighting', 'annual_operating_hours': 2000,
        'electricity_tariff_inr_per_kwh': 8,
        'existing_specs': {'quantity': 10, 'old_w': 60, 'new_w': 9, 'investment_cost_inr': 10000}})
    assert response.status_code == 200, response.text
    rid = next(r for r in response.json()['results'] if r.get('recommendation_id'))['recommendation_id']
    tracking = client.get(f'/api/businesses/{bid}/investment-tracking').json()
    rec = next(i for i in tracking['items'] if i.get('recommendation_id') == rid)
    assert rec['lifecycle_status'] == 'recommended'
    assert rec['classification'] == 'engineering_estimate_not_measured'

    assert client.post(f'/api/businesses/{bid}/recommendations/{rid}/select').status_code == 200
    tracking2 = client.get(f'/api/businesses/{bid}/investment-tracking').json()
    rec2 = next(i for i in tracking2['items'] if i.get('recommendation_id') == rid)
    assert rec2['lifecycle_status'] == 'selected'

    # Historical passport payload is preserved verbatim after later corrections.
    passport = client.post('/api/passport/generate', json=_passport_payload(bid)).json()
    pid = passport['passport_id']
    _activity(client, bid, '2025-05', 500)
    again = client.get(f'/api/passport/{pid}').json()
    assert again == passport


# ---------------------------------------------------------------------------
# Finance readiness
# ---------------------------------------------------------------------------

def test_finance_categories_statuses_and_no_probability_claims(client):
    bid = business(client)  # textile/spinning/kg fixture: profile without location/registration
    result = client.post('/api/finance/check', json={'business_id': bid}).json()
    assert result['completeness_percent'] == pytest.approx(1 / 6 * 100)  # only the complete business profile flag
    assert 'Equipment quotation' in result['missing_documents']
    assert 'not an approval probability' in result['completeness_explanation']
    assert result['not_loan_probability'] is True
    assert 'not a credit score' in result['disclaimer'].lower() or 'no credit scoring' in result['disclaimer'].lower()
    texts = ' '.join(result['next_steps']).lower()
    assert 'loan approval probability' not in texts.replace('not a loan approval probability', '')

    categories = {c['category']: {i['key']: i for i in c['items']} for c in result['evidence_categories']}
    assert categories['Business documentation']['msme_registration']['status'] == 'missing'
    assert categories['Business documentation']['business_profile']['status'] == 'available'  # fixture has process+unit+location
    assert categories['Financial documentation']['financial_statements']['status'] == 'missing'
    assert categories['Energy documentation']['electricity_bills']['status'] == 'missing'
    assert result['next_steps']


def test_finance_evidence_from_records_and_review_required(client):
    bid = business(client)
    _activity(client, bid, '2025-04', 1000)
    _production(client, bid, '2025-04', 400)
    _plan(client, bid)
    result = client.post('/api/finance/check', json={
        'business_id': bid, 'msme_registration_available': True, 'requested_amount_inr': 50000}).json()
    categories = {c['category']: {i['key']: i for i in c['items']} for c in result['evidence_categories']}
    assert categories['Energy documentation']['electricity_bills']['status'] == 'available'
    assert categories['Energy documentation']['electricity_bills']['source'].startswith('confirmed_activity_records')
    assert categories['Operational documentation']['energy_intensity']['status'] == 'available'
    assert categories['Financial documentation']['investment_budget']['status'] == 'available'
    # Self-reported registration without a profile record requires review.
    assert categories['Business documentation']['msme_registration']['status'] == 'requiring_review'
    assert 'MSME / Udyam registration (recorded on profile)' in result['review_required_documents']
    assert result['completeness_percent'] < 100  # quotation + savings calc still missing


# ---------------------------------------------------------------------------
# Integration: stored records -> passport/impact/finance + restart
# ---------------------------------------------------------------------------

def test_restart_persistence_passport_pdf_and_impact(tmp_path):
    url = f"sqlite:///{tmp_path / 'phase3.db'}"

    def make_client():
        engine = create_engine(url)
        Base.metadata.create_all(engine)
        factory = sessionmaker(bind=engine)
        with factory() as db:
            seed_factors(db)

        def override():
            with factory() as db:
                yield db
        app.dependency_overrides[get_db] = override
        return engine, TestClient(app)

    engine, first = make_client()
    try:
        bid = business(first)
        _activity(first, bid, '2025-04', 2000); _production(first, bid, '2025-04', 400)
        _activity(first, bid, '2025-05', 1000); _production(first, bid, '2025-05', 500)
        passport = first.post('/api/passport/generate', json=_passport_payload(bid)).json()
        pid = passport['passport_id']
    finally:
        app.dependency_overrides.clear(); engine.dispose()

    engine, second = make_client()
    try:
        again = second.get(f'/api/passport/{pid}').json()
        assert again['passport_id'] == pid
        pdf = second.get(f'/api/passport/{pid}/pdf')
        assert pdf.status_code == 200 and pdf.content[:4] == b'%PDF'
        text = _text(pdf.content)
        assert f"{again['emissions']['avoided']['kg_co2e']:,.2f}" in text
        body = second.get(f'/api/businesses/{bid}/impact', params={
            'baseline_period': '2025-04', 'current_period': '2025-05'}).json()
        assert body['impact']['absolute_reduction_kg'] == pytest.approx(675)
    finally:
        app.dependency_overrides.clear(); engine.dispose()
