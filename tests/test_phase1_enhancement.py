"""Phase 1 enhancement regressions: pre-fill/provenance, CO2 vs CO2e labels,
duplicate/unit safety and persist=False validation.

All records here are isolated test fixtures on in-memory SQLite; they are
never training data and never touch the live database.
"""
import io

import pytest
from reportlab.pdfgen import canvas

from backend.engines import carbon_engine
from backend.engines.units import convert
from tests.test_workflow import client, business


def _upload(client, bid, name='bill.pdf', content=b'%PDF-test-fixture'):
    uploaded = client.post('/api/documents/upload', data={'business_id': str(bid)},
                           files={'file': (name, content, 'application/pdf')})
    assert uploaded.status_code == 201, uploaded.text
    return uploaded.json()['id']


def _confirm(client, did, period='2025-04', quantity=1000, unit='kWh', tariff=None,
             document_number=None, activity_type='grid_electricity'):
    payload = {'document_id': did, 'period': period, 'confirmed': True,
               'line_items': [{'activity_type': activity_type, 'quantity': quantity, 'unit': unit}]}
    if tariff is not None:
        payload['energy_tariff'] = tariff
    if document_number:
        payload['document_number'] = document_number
    return client.post('/api/documents/confirm', json=payload)


def _led(result):
    return next(r for r in result['results'] if r['action_id'] == 'LED')


# ---------------------------------------------------------------------------
# Task 1/2: recommendation pre-fill, hours semantics, provenance
# ---------------------------------------------------------------------------

def test_recommendation_prefill_from_confirmed_records(client):
    bid = business(client)
    equipment = client.post(f'/api/businesses/{bid}/equipment', json={
        'equipment_type': 'lighting', 'quantity': 10, 'rated_power_kw': 0.06,
        'operating_hours_per_day': 8})
    assert equipment.status_code == 201, equipment.text
    did = _upload(client, bid)
    assert _confirm(client, did, tariff=8).status_code == 200

    response = client.post('/api/recommendations', json={
        'business_id': bid, 'equipment_type': 'lighting', 'operating_days_per_year': 365,
        'existing_specs': {'new_w': 9, 'investment_cost_inr': 10000}})
    assert response.status_code == 200, response.text
    body = response.json()
    led = _led(body)
    # 8 h/day x 365 days = 2920 h/year (never 8 h/year)
    assert led['estimate']['annual_hours'] == pytest.approx(2920)
    assert led['estimate']['annual_energy_savings_kwh'] == pytest.approx(10 * (60 - 9) * 2920 / 1000)
    assert led['estimate']['annual_savings_inr'] == pytest.approx(10 * (60 - 9) * 2920 / 1000 * 8)

    provenance = body['input_provenance']
    assert provenance['electricity_tariff_inr_per_kwh']['category'] == 'user_provided'
    assert provenance['electricity_tariff_inr_per_kwh']['verification_status'] == 'confirmed_document_field'
    assert provenance['electricity_tariff_inr_per_kwh']['value'] == 8
    assert provenance['quantity']['source'].startswith('persisted_equipment:')
    assert provenance['quantity']['category'] == 'user_provided'
    assert provenance['old_w']['value'] == pytest.approx(60)
    assert provenance['old_w']['unit'] == 'W'
    assert provenance['annual_operating_hours']['category'] == 'engineering_estimate'
    assert provenance['annual_operating_hours']['formula'] == '8 h/day x 365 days/year'
    assert provenance['operating_hours_per_day']['value'] == 8
    assert {'quantity', 'old_w', 'electricity_tariff_inr_per_kwh',
            'annual_operating_hours'} <= set(body['prefilled_fields'])
    # Estimates are never labelled measured.
    assert led['estimate']['evidence_quality'] == 'engineering_estimate_from_user_inputs'
    assert led['estimate']['input_provenance']['electricity_tariff_inr_per_kwh']['value'] == 8


def test_user_values_are_never_overwritten_by_prefill(client):
    bid = business(client)
    assert client.post(f'/api/businesses/{bid}/equipment', json={
        'equipment_type': 'lighting', 'quantity': 10, 'rated_power_kw': 0.06,
        'operating_hours_per_day': 8}).status_code == 201
    response = client.post('/api/recommendations', json={
        'business_id': bid, 'equipment_type': 'lighting', 'annual_operating_hours': 2000,
        'electricity_tariff_inr_per_kwh': 7,
        'existing_specs': {'quantity': 4, 'old_w': 50, 'new_w': 9, 'investment_cost_inr': 10000}})
    assert response.status_code == 200, response.text
    body = response.json()
    led = _led(body)
    assert led['estimate']['annual_energy_savings_kwh'] == pytest.approx(4 * (50 - 9) * 2000 / 1000)
    assert body['effective_inputs']['existing_specs']['quantity'] == 4
    assert body['effective_inputs']['electricity_tariff_inr_per_kwh'] == 7
    assert 'quantity' not in body['prefilled_fields']


def test_unconfirmed_extracted_tariff_requires_review_and_is_not_applied(client):
    bid = business(client)
    data = io.BytesIO()
    doc = canvas.Canvas(data)
    for i, line in enumerate(['TEST Electricity bill', 'Invoice Number: TEST-001',
                              'Billing Period: 2025-04', 'Billed Units: 1200 kWh',
                              'Energy Tariff: 8 INR/kWh', 'Total Amount INR: 10100']):
        doc.drawString(40, 800 - i * 30, line)
    doc.save()
    did = _upload(client, bid, 'tariff-bill.pdf', data.getvalue())
    extracted = client.post('/api/documents/extract', json={'document_id': did, 'provider': 'local'})
    assert extracted.status_code == 200, extracted.text
    assert extracted.json()['extraction']['energy_tariff'] == 8
    # Confirm the document WITHOUT confirming the tariff field.
    payload = {'document_id': did, 'period': '2025-04', 'confirmed': True,
               'line_items': [{'activity_type': 'grid_electricity', 'quantity': 1200, 'unit': 'kWh'}]}
    assert client.post('/api/documents/confirm', json=payload).status_code == 200

    evidence = client.get(f'/api/businesses/{bid}/evidence').json()
    candidate = evidence['tariff_candidates'][-1]
    assert candidate['category'] == 'extracted_unconfirmed'
    assert candidate['verification_status'] == 'extracted_tariff_requires_review'

    response = client.post('/api/recommendations', json={
        'business_id': bid, 'equipment_type': 'lighting', 'annual_operating_hours': 2000,
        'existing_specs': {'quantity': 10, 'old_w': 60, 'new_w': 9, 'investment_cost_inr': 10000}})
    assert response.status_code == 200, response.text
    body = response.json()
    led = _led(body)
    tariff_prov = body['input_provenance']['electricity_tariff_inr_per_kwh']
    assert tariff_prov['category'] == 'extracted_unconfirmed'
    assert tariff_prov['candidate_value'] == 8
    assert tariff_prov['applied'] is False
    assert tariff_prov['requires_review'] is True
    # kWh savings are computed, but money savings stay unavailable.
    assert led['estimate']['annual_energy_savings_kwh'] == pytest.approx(1020)
    assert led['estimate']['annual_savings_inr'] is None


def test_hours_per_day_times_days_equals_annual_hours(client):
    response = client.post('/api/recommendations', json={
        'equipment_type': 'lighting', 'operating_hours_per_day': 8,
        'operating_days_per_year': 365, 'electricity_tariff_inr_per_kwh': 8,
        'existing_specs': {'quantity': 10, 'old_w': 60, 'new_w': 9, 'investment_cost_inr': 10000}})
    assert response.status_code == 200, response.text
    led = _led(response.json())
    assert led['estimate']['annual_hours'] == pytest.approx(2920)


def test_legacy_ambiguous_operating_hours_is_rejected(client):
    response = client.post('/api/recommendations', json={
        'equipment_type': 'lighting', 'operating_hours': 8,
        'existing_specs': {'quantity': 10, 'old_w': 60, 'new_w': 9}})
    assert response.status_code == 422
    assert 'annual_operating_hours' in response.text
    assert 'operating_hours_per_day' in response.text


def test_hours_per_day_without_days_cannot_derive_annual(client):
    response = client.post('/api/recommendations', json={
        'equipment_type': 'lighting', 'operating_hours_per_day': 8,
        'electricity_tariff_inr_per_kwh': 8,
        'existing_specs': {'quantity': 10, 'old_w': 60, 'new_w': 9, 'investment_cost_inr': 10000}})
    assert response.status_code == 200, response.text
    body = response.json()
    led = _led(body)
    assert led['estimate'] is None
    assert 'annual_hours' in led['missing_inputs']
    annual_prov = body['input_provenance']['annual_operating_hours']
    assert annual_prov['category'] == 'unavailable'
    assert annual_prov['value'] is None
    assert body['input_provenance']['operating_hours_per_day']['value'] == 8


def test_conflicting_explicit_hours_are_rejected(client):
    response = client.post('/api/recommendations', json={
        'equipment_type': 'lighting', 'annual_operating_hours': 2000,
        'operating_hours_per_day': 8, 'operating_days_per_year': 365,
        'existing_specs': {'quantity': 10, 'old_w': 60, 'new_w': 9}})
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Task 3: CO2 vs CO2e correctness (labels only, numbers unchanged)
# ---------------------------------------------------------------------------

def test_co2_only_and_mixed_scope_labels(client):
    bid = business(client)
    assert client.post('/api/activities/manual', json={
        'business_id': bid, 'activity_type': 'grid_electricity', 'quantity': 1000,
        'unit': 'kWh', 'period': '2025-04'}).status_code == 201
    assert client.post('/api/activities/manual', json={
        'business_id': bid, 'activity_type': 'diesel', 'quantity': 100,
        'unit': 'kg', 'period': '2025-04'}).status_code == 201

    summary = client.get(f'/api/emissions/summary?business_id={bid}').json()
    detail = {entry['scope_label']: entry for entry in summary['by_scope_detail']}
    assert detail['Scope 2']['emissions_label'] == 'CO2'
    assert detail['Scope 2']['kg'] == pytest.approx(675)
    assert detail['Scope 1']['emissions_label'] == 'CO2e'
    assert summary['by_scope_labels'] == {'Scope 2': 'CO2', 'Scope 1': 'CO2e'}
    by_type = {row['activity_type']: row['emissions_label'] for row in summary['by_activity_type']}
    assert by_type == {'grid_electricity': 'CO2', 'diesel': 'CO2e'}
    # Mixed inventory total remains CO2e by inventory convention.
    assert summary['emissions_label'] == 'CO2e'

    overview = client.get('/api/overview').json()
    assert overview['emissions_label'] == 'CO2e'
    assert overview['emissions_unit'] == 't CO2e'


def test_grid_only_overview_is_labelled_co2(client):
    bid = business(client)
    assert client.post('/api/activities/manual', json={
        'business_id': bid, 'activity_type': 'grid_electricity', 'quantity': 1000,
        'unit': 'kWh', 'period': '2025-04'}).status_code == 201
    overview = client.get('/api/overview').json()
    assert overview['emissions_label'] == 'CO2'
    assert overview['emissions_tco2e'] == pytest.approx(0.675)
    direct = carbon_engine.calculate('grid_electricity', 1000, 'kWh', '2025-04')
    assert direct.emissions_label == 'CO2'
    assert 'CO2-only' in direct.formula
    assert direct.kg_co2e == pytest.approx(675)


def test_calculation_history_is_preserved(client):
    bid = business(client)
    created = client.post('/api/emissions/calculate', json={
        'business_id': bid, 'activity_type': 'grid_electricity', 'quantity': 1000,
        'unit': 'kWh', 'period': '2025-04'}).json()
    aid = created['activity_id']
    assert client.put(f'/api/activities/{aid}', json={'quantity': 800}).status_code == 200
    history = client.get(f'/api/emissions/history?business_id={bid}&activity_id={aid}').json()
    assert [row['quantity'] for row in history] == [1000, 800]
    assert history[0]['result']['kg_co2e'] == pytest.approx(675)
    summary = client.get(f'/api/emissions/summary?business_id={bid}').json()
    assert summary['total_kg_co2e'] == pytest.approx(540)


# ---------------------------------------------------------------------------
# Task 4: duplicate and unit safety
# ---------------------------------------------------------------------------

def test_metric_tonne_conversion_is_1000_kg(client):
    assert convert(1, 'mt', 'kg').value == pytest.approx(1000)
    assert convert(1, 'metric_tonne', 'kg').value == pytest.approx(1000)
    assert convert(2, 'mt', 'tonne').value == pytest.approx(2)
    api_result = client.post('/api/units/convert', json={'value': 3, 'from_unit': 'mt', 'to_unit': 'kg'})
    assert api_result.status_code == 200
    assert api_result.json()['output']['value'] == pytest.approx(3000)


def test_bare_gas_alias_is_not_guessed_as_natural_gas():
    assert carbon_engine.resolve_activity_type('gas') != 'natural_gas'
    result = carbon_engine.calculate('gas', 100, 'kg', '2025-04')
    assert result.status == 'blocked'
    assert result.block_code == 'no_factor'
    assert carbon_engine.calculate('natural_gas', 100, 'kg', '2025-04').status == 'calculated'


def test_duplicate_activity_with_equivalent_units(client):
    bid = business(client)
    created = client.post('/api/activities/manual', json={
        'business_id': bid, 'activity_type': 'grid_electricity', 'quantity': 1,
        'unit': 'MWh', 'period': '2025-04'})
    assert created.status_code == 201, created.text
    duplicate = client.post('/api/activities/manual', json={
        'business_id': bid, 'activity_type': 'grid_electricity', 'quantity': 1000,
        'unit': 'kWh', 'period': '2025-04'})
    assert duplicate.status_code == 422
    assert 'duplicate_activity' in duplicate.text

    assert client.post('/api/activities/manual', json={
        'business_id': bid, 'activity_type': 'diesel', 'quantity': 1,
        'unit': 'mt', 'period': '2025-05'}).status_code == 201
    duplicate_tonne = client.post('/api/activities/manual', json={
        'business_id': bid, 'activity_type': 'diesel', 'quantity': 1000,
        'unit': 'kg', 'period': '2025-05'})
    assert duplicate_tonne.status_code == 422
    assert 'duplicate_activity' in duplicate_tonne.text


def test_duplicate_without_invoice_number_and_within_one_confirmation(client):
    bid = business(client)
    first = _upload(client, bid, 'first.pdf', b'%PDF-first-bill')
    assert _confirm(client, first, period='2025-06', quantity=500).status_code == 200
    second = _upload(client, bid, 'second.pdf', b'%PDF-second-bill')
    duplicate_bill = _confirm(client, second, period='2025-06', quantity=500)
    assert duplicate_bill.status_code == 422
    assert 'duplicate_activity' in duplicate_bill.text

    third = _upload(client, bid, 'third.pdf', b'%PDF-third-bill')
    payload = {'document_id': third, 'period': '2025-07', 'confirmed': True, 'line_items': [
        {'activity_type': 'grid_electricity', 'quantity': 1, 'unit': 'MWh'},
        {'activity_type': 'grid_electricity', 'quantity': 1000, 'unit': 'kWh'}]}
    within = client.post('/api/documents/confirm', json=payload)
    assert within.status_code == 422
    assert 'duplicate_activity' in within.text
    # Nothing was confirmed/stored from the rejected confirmation.
    assert client.get(f'/api/activities?business_id={bid}').json().__len__() == 1


def test_factor_availability_uses_one_rule(client):
    from backend.engines import data_registry as registry
    assert registry.factor_is_available(0.675, 'published_reference') is True
    assert registry.factor_is_available(None, 'published_reference') is False
    assert registry.factor_is_available(1.0, 'Unavailable') is False
    factors = {row['factor_id']: row for row in client.get('/api/factors').json()}
    assert factors['CEA-2025-26']['available'] is True
    assert factors['PENDING-cotton_fibre']['available'] is False
    for record in registry.load_factors():
        assert record.is_available == registry.factor_is_available(
            record.factor_value, record.verification_status)


# ---------------------------------------------------------------------------
# Task 4/5: persist=False must still validate
# ---------------------------------------------------------------------------

def test_persist_false_preview_still_validates(client):
    bid = business(client)
    valid = client.post('/api/emissions/calculate', json={
        'business_id': bid, 'activity_type': 'grid_electricity', 'quantity': 100,
        'unit': 'kWh', 'period': '2025-04', 'persist': False})
    assert valid.status_code == 200, valid.text
    assert valid.json()['status'] == 'calculated'
    assert client.get(f'/api/activities?business_id={bid}').json() == []

    bad_quantity = client.post('/api/emissions/calculate', json={
        'business_id': bid, 'activity_type': 'grid_electricity', 'quantity': -5,
        'unit': 'kWh', 'period': '2025-04', 'persist': False})
    assert bad_quantity.status_code == 422
    assert 'validation_failed' in bad_quantity.text

    bad_unit = client.post('/api/emissions/calculate', json={
        'business_id': bid, 'activity_type': 'grid_electricity', 'quantity': 5,
        'unit': 'furlong', 'period': '2025-04', 'persist': False})
    assert bad_unit.status_code == 422
    assert 'unit_invalid' in bad_unit.text

    bad_period = client.post('/api/emissions/calculate', json={
        'activity_type': 'grid_electricity', 'quantity': 5,
        'unit': 'kWh', 'period': '2025-13', 'persist': False})
    assert bad_period.status_code == 422

    # A preview identical to a stored activity is a duplicate, not a silent pass.
    assert client.post('/api/activities/manual', json={
        'business_id': bid, 'activity_type': 'grid_electricity', 'quantity': 100,
        'unit': 'kWh', 'period': '2025-04'}).status_code == 201
    duplicate_preview = client.post('/api/emissions/calculate', json={
        'business_id': bid, 'activity_type': 'grid_electricity', 'quantity': 100000,
        'unit': 'Wh', 'period': '2025-04', 'persist': False})
    assert duplicate_preview.status_code == 422
    assert 'duplicate_activity' in duplicate_preview.text
