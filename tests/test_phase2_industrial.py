"""Phase 2 industrial-intelligence regressions.

Steel artifacts are read-only here: nothing retrains or rewrites them.
Business records are isolated in-memory/file SQLite fixtures.
"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base, get_db
from backend.engines import industrial_engine
from backend.main import app
from backend.models.database_models import Activity, Business, Production
from backend.seed import seed_factors
from tests.test_workflow import client, business


def _energy(client, bid, period, quantity=1000, unit='kWh'):
    r = client.post('/api/activities/manual', json={
        'business_id': bid, 'activity_type': 'grid_electricity',
        'quantity': quantity, 'unit': unit, 'period': period})
    assert r.status_code == 201, r.text
    return r


def _production(client, bid, period, quantity=400, unit='kg'):
    r = client.post('/api/production', json={
        'business_id': bid, 'period': period, 'quantity': quantity, 'unit': unit})
    assert r.status_code == 201, r.text
    return r


def _direct_session():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    db = factory()
    seed_factors(db)
    row = Business(name='Direct fixture', sector='Textile', location='Indore',
                   manufacturing_process='weaving', production_unit='kg')
    db.add(row)
    db.commit()
    return engine, db, row.id


# ---------------------------------------------------------------------------
# Energy intensity
# ---------------------------------------------------------------------------

def test_valid_intensity_and_unit_normalization(client):
    bid = business(client)
    _energy(client, bid, '2025-04', 1000)
    _production(client, bid, '2025-04', 400, 'kg')
    _energy(client, bid, '2025-05', 2000)
    _production(client, bid, '2025-05', 2, 'tonne')

    body = client.get(f'/api/businesses/{bid}/energy-intensity').json()
    april, may = body['periods']
    assert april['status'] == 'calculated'
    assert april['intensity_value'] == pytest.approx(2.5)
    assert april['intensity_unit'] == 'kWh/kg'
    assert april['measurement_type'] == 'derived'
    assert april['electricity_source_activity_ids']
    assert april['production_record_id']
    # 2 tonne normalizes to 2000 kg -> 1.0 kWh/kg, amounts not mixed across units raw.
    assert may['production_normalized_quantity'] == pytest.approx(2000)
    assert may['production_normalized_unit'] == 'kg'
    assert may['intensity_value'] == pytest.approx(1.0)
    assert body['fuel_energy_included'] is False
    assert body['summary']['paired_periods'] == 2


def test_missing_and_mismatched_periods_are_explained_not_zero(client):
    bid = business(client)
    _energy(client, bid, '2025-04', 1000)          # energy only
    _production(client, bid, '2025-05', 400)       # production only (mismatched period)

    body = client.get(f'/api/businesses/{bid}/energy-intensity').json()
    by_period = {e['period']: e for e in body['periods']}
    assert by_period['2025-04']['intensity_value'] is None
    assert [r['code'] for r in by_period['2025-04']['reasons']] == ['production_missing']
    assert by_period['2025-05']['intensity_value'] is None
    assert [r['code'] for r in by_period['2025-05']['reasons']] == ['energy_missing']
    assert body['summary']['energy_only_periods'] == ['2025-04']
    assert body['summary']['production_only_periods'] == ['2025-05']
    assert body['summary']['paired_periods'] == 0

    energy = client.get(f'/api/businesses/{bid}/energy').json()
    row = next(r for r in energy['periods'] if r['period'] == '2025-04')
    assert row['intensity'] is None
    assert row['intensity_unavailable_reason'] == 'production_missing'
    assert energy['data_coverage']['production_only_periods'] == ['2025-05']


def test_zero_production_is_unavailable_not_zero_intensity():
    engine, db, bid = _direct_session()
    try:
        db.add(Activity(business_id=bid, activity_type='grid_electricity', period='2025-04',
                        quantity=1000, unit='kWh', confirmed=True, source_type='manual'))
        db.add(Production(business_id=bid, period='2025-04', quantity=0, unit='kg'))
        db.commit()
        body = industrial_engine.energy_intensity(db, bid)
        entry = body['periods'][0]
        assert entry['intensity_value'] is None
        assert [r['code'] for r in entry['reasons']] == ['production_zero']
    finally:
        db.close(); engine.dispose()


def test_invalid_production_and_energy_units_are_rejected():
    engine, db, bid = _direct_session()
    try:
        db.add(Activity(business_id=bid, activity_type='grid_electricity', period='2025-04',
                        quantity=1000, unit='parsecs', confirmed=True, source_type='manual'))
        db.add(Production(business_id=bid, period='2025-04', quantity=10, unit='kWh'))
        db.commit()
        body = industrial_engine.energy_intensity(db, bid)
        codes = [r['code'] for r in body['periods'][0]['reasons']]
        assert 'energy_unit_invalid' in codes
        assert 'invalid_production_unit' in codes
        assert body['periods'][0]['intensity_value'] is None
    finally:
        db.close(); engine.dispose()


def test_duplicate_production_post_updates_single_record(client):
    bid = business(client)
    _energy(client, bid, '2025-04', 1000)
    _production(client, bid, '2025-04', 400)
    _production(client, bid, '2025-04', 500)  # upsert, not a second record

    rows = client.get(f'/api/production/{bid}').json()
    assert len(rows) == 1
    assert rows[0]['quantity'] == 500
    body = client.get(f'/api/businesses/{bid}/energy-intensity').json()
    assert len(body['periods']) == 1
    assert body['periods'][0]['intensity_value'] == pytest.approx(2.0)


def test_yearly_aggregation_and_fuel_exclusion(client):
    bid = business(client)
    _energy(client, bid, '2025-04', 1000); _production(client, bid, '2025-04', 400)
    _energy(client, bid, '2025-05', 2000); _production(client, bid, '2025-05', 600)
    _energy(client, bid, '2025-06', 900)  # incomplete month in the same year
    assert client.post('/api/activities/manual', json={
        'business_id': bid, 'activity_type': 'diesel', 'quantity': 100,
        'unit': 'kg', 'period': '2025-04'}).status_code == 201

    body = client.get(f'/api/businesses/{bid}/energy-intensity', params={'granularity': 'yearly'}).json()
    year = body['periods'][0]
    assert year['period'] == '2025'
    assert year['energy_kwh'] == pytest.approx(3000)
    assert year['intensity_value'] == pytest.approx(3000 / 1000)
    assert year['calculated_months'] == ['2025-04', '2025-05']
    assert [m['period'] for m in year['incomplete_months']] == ['2025-06']
    assert body['summary']['fuel_periods_excluded_from_intensity'] == ['2025-04']
    assert len(body['monthly_detail']) == 3


def test_intensity_endpoint_validation(client):
    assert client.get('/api/businesses/999999/energy-intensity').status_code == 404
    assert client.get('/api/businesses/999999/data-readiness').status_code == 404
    bid = business(client)
    assert client.get(f'/api/businesses/{bid}/energy-intensity', params={'granularity': 'daily'}).status_code == 422


def test_industrial_data_persists_across_restart(tmp_path):
    """File-backed restart: a fresh engine/TestClient on the same DB file sees the records."""
    db_path = tmp_path / 'phase2.db'
    url = f'sqlite:///{db_path}'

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
        _energy(first, bid, '2025-04', 1000)
        _production(first, bid, '2025-04', 400)
    finally:
        app.dependency_overrides.clear(); engine.dispose()

    engine, second = make_client()
    try:
        body = second.get(f'/api/businesses/{bid}/energy-intensity').json()
        assert body['periods'][0]['intensity_value'] == pytest.approx(2.5)
        rows = second.get(f'/api/production/{bid}').json()
        assert len(rows) == 1 and rows[0]['quantity'] == 400
    finally:
        app.dependency_overrides.clear(); engine.dispose()


# ---------------------------------------------------------------------------
# Anomaly intelligence
# ---------------------------------------------------------------------------

def test_anomaly_explanations_are_structured_and_honest(client):
    body = client.get('/api/analytics/anomalies', params={'limit': 24}).json()
    assert body['available'] is True
    assert body['status'] == 'available'
    assert 'not probabilities' in body['score_interpretation'].lower()
    assert 'precision' in body['accuracy_note']
    bands = {entry['band'] for entry in body['severity_thresholds']}
    assert bands == {'high_statistical_deviation', 'elevated_statistical_deviation', 'flagged_statistical_deviation'}
    # Artifact points keep their exact original shape (browser workflow deep-equality).
    assert set(body['points'][0]) == {'timestamp', 'actual', 'expected', 'deviation', 'score', 'flagged'}

    top = body['top_anomalies'][0]
    assert top['severity_band'] in bands
    assert top['period'] == top['timestamp'][:7]
    assert top['deviation_percent_vs_expected'] is not None
    assert 'what_happened' in top and 'how_unusual' in top
    assert top['evidence_summary']['flagged_total'] == body['flagged_total'] > 0
    assert top['hypotheses'] and all(h.startswith('HYPOTHESIS') for h in top['hypotheses'])
    assert len(top['investigation_steps']) >= 3
    assert 'not a confirmed fault' in top['suggested_investigation'].lower()


def test_anomaly_insufficient_data_gate(tmp_path, monkeypatch):
    monkeypatch.setattr(industrial_engine, 'ANOMALY_PATH', tmp_path / 'missing.json')
    body = industrial_engine.anomaly_series()
    assert body['available'] is False
    assert body['status'] == 'insufficient_data'
    assert body['top_anomalies'] == [] and body['points'] == []


# ---------------------------------------------------------------------------
# Forecasting audit surface
# ---------------------------------------------------------------------------

def test_forecast_replay_metadata_and_feature_consistency(client, tmp_path, monkeypatch):
    body = client.get('/api/analytics/forecast', params={'limit': 24}).json()
    assert body['forecast_type'] == 'held_out_test_replay'
    assert body['training_industry'] == 'steel'
    assert body['prediction_horizon'] == 'one 15-minute interval ahead'
    assert 'not a forecast for any business' in body['forecast_type_explanation']
    assert body['metrics']['mae'] == pytest.approx(3.985402, abs=1e-4)
    assert 'Mean absolute error' in body['metrics_interpretation']['mae']
    assert body['feature_consistency']['status'] == 'verified'
    assert body['feature_consistency']['feature_count'] == 17
    assert body['feature_consistency']['feature_order_match'] is True
    assert set(body['points'][0]) == {'timestamp', 'actual', 'predicted', 'naive'}
    assert body['limitations']

    wrong = tmp_path / 'preprocessing_config.json'
    wrong.write_text('{"features": ["only_one"]}', encoding='utf-8')
    monkeypatch.setattr(industrial_engine, 'PREPROCESSING_PATH', wrong)
    assert industrial_engine._feature_consistency()['status'] == 'mismatch'


def test_business_forecast_remains_explicitly_unavailable(client):
    bid = business(client)
    energy = client.get(f'/api/businesses/{bid}/energy').json()
    assert energy['forecast']['available'] is False
    assert energy['forecast']['status'] == 'insufficient_data'
    readiness = client.get(f'/api/businesses/{bid}/data-readiness').json()
    assert readiness['business_forecast']['available'] is False
    assert 'steel' in readiness['business_forecast']['reason'].lower()


# ---------------------------------------------------------------------------
# Textile data readiness + baseline gate
# ---------------------------------------------------------------------------

def test_textile_readiness_insufficient_and_gaps(client):
    bid = business(client)  # textile / spinning / kg
    _energy(client, bid, '2025-01', 1000); _production(client, bid, '2025-01', 400)
    _energy(client, bid, '2025-03', 1200); _production(client, bid, '2025-03', 400)

    body = client.get(f'/api/businesses/{bid}/data-readiness').json()
    assert body['is_textile_industry'] is True
    assert body['baseline_readiness']['status'] == 'insufficient_data'
    assert body['baseline_readiness']['paired_periods_available'] == 2
    assert body['training_plan']['status'] == 'insufficient_data'
    assert body['coverage']['missing_months_in_span'] == ['2025-02']
    assert any('Add 10 more' in item for item in body['next_required_data'])
    assert body['own_historical_baseline']['available'] is False  # needs >= 3 paired


def test_readiness_sufficient_proposes_plan_and_baseline_trains_on_paired_records(client):
    bid = business(client)
    months = []
    year, month = 2024, 4
    for _ in range(12):
        period = f'{year:04d}-{month:02d}'
        months.append(period)
        _energy(client, bid, period, 800 + month * 10)
        _production(client, bid, period, 400)
        month += 1
        if month == 13:
            year, month = year + 1, 1

    body = client.get(f'/api/businesses/{bid}/data-readiness').json()
    assert body['baseline_readiness']['status'] == 'sufficient_for_training_plan'
    assert body['training_plan']['status'] == 'ready_to_propose'
    assert body['own_historical_baseline']['available'] is True
    assert body['coverage']['paired_periods'] == 12

    trained = client.post('/api/analytics/baseline', params={'business_id': bid})
    assert trained.status_code == 200, trained.text
    result = trained.json()
    artifact = Path(result['artifact'])
    try:
        assert result['status'] == 'trained'
        assert result['records'] == 12
        assert result['metrics']['test_records'] >= 1
        assert 'confirmed grid-electricity' in result['energy_source']
    finally:
        artifact.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Benchmark applicability
# ---------------------------------------------------------------------------

def test_benchmark_applicability_and_labelling(client):
    dyeing = client.get('/api/analytics/benchmark', params={
        'process': 'dyeing', 'electricity_kwh': 710, 'production_kg': 1000}).json()
    assert dyeing['benchmark_type'] == 'external_published_reference'
    assert dyeing['is_regulatory_limit'] is False
    assert dyeing['own_historical_baseline']['available'] is False
    assert dyeing['comparison']['is_regulatory_limit'] is False
    assert dyeing['comparison']['comparable'] is True
    assert dyeing['comparison']['source_url']
    assert dyeing['comparison']['reference_period']

    knitting = client.get('/api/analytics/benchmark', params={'process': 'knitting'}).json()
    assert knitting['references'] and all(r['process'] == 'knitting' for r in knitting['references'])
    assert all(r['is_regulatory_limit'] is False for r in knitting['references'])
    assert all(r['benchmark_type'] == 'external_published_reference' for r in knitting['references'])

    missing = client.get('/api/analytics/benchmark', params={'process': 'other'}).json()
    assert missing['available'] is False
    assert missing['message']  # preserved message is asserted verbatim by the browser workflow


def test_own_baseline_distinct_from_external_benchmark(client):
    bid = business(client)
    for period, kwh in [('2025-04', 1000), ('2025-05', 1200), ('2025-06', 800)]:
        _energy(client, bid, period, kwh)
        _production(client, bid, period, 400)
    body = client.get(f'/api/businesses/{bid}/energy-intensity').json()
    baseline = body['own_historical_baseline']
    assert baseline['available'] is True
    assert baseline['median_intensity'] == pytest.approx(2.5)  # median of 2.5, 3.0, 2.0
    assert 'not an external' in baseline['basis'].lower()
    energy = client.get(f'/api/businesses/{bid}/energy').json()
    assert energy['own_baseline']['available'] is True
    assert energy['own_baseline']['median_intensity'] == pytest.approx(2.5)
