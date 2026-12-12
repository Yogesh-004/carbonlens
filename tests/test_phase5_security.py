"""Phase 5 security regressions: authentication, sessions, business isolation,
file safety, backup/restore and production configuration.

Auth-required mode is enabled per-test via monkeypatch; the default local
mode (used by all pre-existing tests) remains anonymous. Fixtures are
isolated in-memory/file SQLite databases.
"""
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend import config
from backend.database import Base, get_db
from backend.engines import document_engine
from backend.main import app
from backend.models.database_models import AuthSession, Business, User
from backend.seed import seed_factors
from tools.backup_db import backup_database
from tools.restore_db import restore_database


@pytest.fixture
def auth_env(tmp_path, monkeypatch):
    """In-memory app with auth REQUIRED; returns (factory, session_factory)."""
    monkeypatch.setattr(config, "REQUIRE_AUTH", True)
    monkeypatch.setattr(config, "IS_PRODUCTION", False)
    monkeypatch.setattr(document_engine, "UPLOAD_DIR", tmp_path)
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        seed_factors(db)

    def override():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override
    clients = []

    def make_client():
        client = TestClient(app)
        clients.append(client)
        return client

    try:
        yield make_client, factory
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _register(client, email='owner@example.com', password='correct-horse-1'):
    r = client.post('/api/auth/register', json={'email': email, 'password': password})
    assert r.status_code == 201, r.text
    return r


def _business(client, name='Owner Mill'):
    r = client.post('/api/businesses', json={'name': name, 'sector': 'Textile', 'location': 'Indore'})
    assert r.status_code == 201, r.text
    return r.json()['id']


# ---------------------------------------------------------------------------
# Authentication lifecycle
# ---------------------------------------------------------------------------

def test_register_login_logout_and_me(auth_env):
    make_client, _factory = auth_env
    client = make_client()
    assert client.get('/api/auth/me').json() == {
        'auth_required': True, 'authenticated': False, 'user': None}
    assert client.get('/api/businesses').status_code == 401

    registered = _register(client)
    cookie = registered.headers.get('set-cookie', '')
    assert 'cl_session=' in cookie and 'HttpOnly' in cookie
    me = client.get('/api/auth/me').json()
    assert me['authenticated'] is True and me['user']['email'] == 'owner@example.com'

    other = make_client()
    wrong = other.post('/api/auth/login', json={'email': 'owner@example.com', 'password': 'nope-nope-1'})
    assert wrong.status_code == 401
    assert wrong.json()['detail']['code'] == 'invalid_credentials'
    logged = other.post('/api/auth/login', json={'email': 'OWNER@example.com', 'password': 'correct-horse-1'})
    assert logged.status_code == 200

    assert client.post('/api/auth/logout').status_code == 200
    assert client.get('/api/auth/me').json()['authenticated'] is False
    assert client.get('/api/businesses').status_code == 401


def test_expired_session_is_rejected(auth_env):
    make_client, factory = auth_env
    client = make_client()
    _register(client)
    with factory() as db:
        row = db.scalar(select(AuthSession))
        row.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
        db.commit()
    assert client.get('/api/auth/me').json()['authenticated'] is False
    assert client.get('/api/businesses').status_code == 401
    with factory() as db:
        assert db.scalar(select(AuthSession)) is None  # purged


def test_passwords_are_never_stored_in_plaintext(auth_env):
    make_client, factory = auth_env
    client = make_client()
    _register(client, password='super-secret-9')
    with factory() as db:
        user = db.scalar(select(User))
        assert 'super-secret-9' not in user.password_hash
        assert user.password_hash.startswith('pbkdf2_sha256$')
        sessions = db.scalars(select(AuthSession)).all()
        assert sessions and len(sessions[0].token_hash) == 64  # hashed, not the cookie value


def test_auth_rate_limit(auth_env, monkeypatch):
    monkeypatch.setattr(config, 'AUTH_RATE_LIMIT_ATTEMPTS', 3)
    make_client, _factory = auth_env
    client = make_client()
    for _ in range(3):
        assert client.post('/api/auth/login', json={
            'email': 'ghost@example.com', 'password': 'whatever-1'}).status_code == 401
    limited = client.post('/api/auth/login', json={
        'email': 'ghost@example.com', 'password': 'whatever-1'})
    assert limited.status_code == 429


# ---------------------------------------------------------------------------
# Business isolation
# ---------------------------------------------------------------------------

def test_cross_business_access_is_uniform_404(auth_env):
    make_client, _factory = auth_env
    a, b = make_client(), make_client()
    _register(a, 'a@example.com')
    _register(b, 'b@example.com')
    bid_a = _business(a, 'A Mill')
    bid_b = _business(b, 'B Mill')

    # Each user sees only their own business.
    assert [row['id'] for row in a.get('/api/businesses').json()] == [bid_a]
    assert [row['id'] for row in b.get('/api/businesses').json()] == [bid_b]

    for label, response in [
        ('get', b.get(f'/api/businesses/{bid_a}')),
        ('summary', b.get('/api/emissions/summary', params={'business_id': bid_a})),
        ('evidence', b.get(f'/api/businesses/{bid_a}/evidence')),
        ('energy', b.get(f'/api/businesses/{bid_a}/energy')),
        ('readiness', b.get(f'/api/businesses/{bid_a}/data-readiness')),
        ('impact', b.get(f'/api/businesses/{bid_a}/impact', params={
            'baseline_period': '2025-04', 'current_period': '2025-05'})),
        ('production-list', b.get(f'/api/production/{bid_a}')),
        ('equipment-list', b.get(f'/api/businesses/{bid_a}/equipment')),
        ('tracking', b.get(f'/api/businesses/{bid_a}/investment-tracking')),
    ]:
        assert response.status_code == 404, (label, response.text)

    cross_write = b.post('/api/activities/manual', json={
        'business_id': bid_a, 'activity_type': 'grid_electricity',
        'quantity': 100, 'unit': 'kWh', 'period': '2025-04'})
    assert cross_write.status_code == 404
    cross_upload = b.post('/api/documents/upload', data={'business_id': str(bid_a)},
                          files={'file': ('bill.pdf', b'%PDF-x', 'application/pdf')})
    assert cross_upload.status_code == 404
    # A's records are untouched by B's attempts.
    assert a.get('/api/activities').json() == []


def test_passport_and_document_ownership(auth_env):
    make_client, _factory = auth_env
    a, b = make_client(), make_client()
    _register(a, 'a2@example.com')
    _register(b, 'b2@example.com')
    bid_a = _business(a, 'A2 Mill')
    uploaded = a.post('/api/documents/upload', data={'business_id': str(bid_a)},
                      files={'file': ('bill.pdf', b'%PDF-real-enough', 'application/pdf')})
    assert uploaded.status_code == 201, uploaded.text
    doc_id = uploaded.json()['id']
    assert b.get(f'/api/documents/{doc_id}/original', params={'business_id': bid_a}).status_code == 404
    assert b.post('/api/documents/extract', json={'document_id': doc_id}).status_code == 404

    passport = a.post('/api/passport/generate', json={
        'business_id': bid_a, 'intervention_name': 'TEST LED',
        'baseline_period': '2025-04', 'current_period': '2025-05',
        'baseline_energy_kwh': 1000, 'current_energy_kwh': 800})
    assert passport.status_code == 201, passport.text
    pid = passport.json()['passport_id']
    assert b.get(f'/api/passport/{pid}').status_code == 404
    assert b.get(f'/api/passport/{pid}/pdf').status_code == 404
    assert a.get(f'/api/passport/{pid}/pdf').status_code == 200


def test_legacy_unclaimed_business_claim_flow(auth_env, monkeypatch):
    monkeypatch.setattr(config, 'CLAIM_CODE', 'test-claim-code')
    make_client, factory = auth_env
    with factory() as db:
        legacy = Business(name='Legacy Demo Mill', sector='Textile', location='Old Town')
        db.add(legacy)
        db.commit()
        legacy_id = legacy.id

    client = make_client()
    _register(client, 'claimer@example.com')
    assert client.get(f'/api/businesses/{legacy_id}').status_code == 404
    assert client.get('/api/businesses').json() == []
    wrong = client.post('/api/auth/claim-business', json={
        'business_id': legacy_id, 'claim_code': 'wrong-code'})
    assert wrong.status_code == 403
    claimed = client.post('/api/auth/claim-business', json={
        'business_id': legacy_id, 'claim_code': 'test-claim-code'})
    assert claimed.status_code == 200
    assert client.get(f'/api/businesses/{legacy_id}').status_code == 200


def test_overview_counts_are_scoped_to_owner(auth_env):
    make_client, _factory = auth_env
    a, b = make_client(), make_client()
    _register(a, 'a3@example.com')
    _register(b, 'b3@example.com')
    bid_a = _business(a, 'A3 Mill')
    made = a.post('/api/activities/manual', json={
        'business_id': bid_a, 'activity_type': 'grid_electricity',
        'quantity': 1000, 'unit': 'kWh', 'period': '2025-04'})
    assert made.status_code == 201, made.text
    overview_a = a.get('/api/overview').json()
    overview_b = b.get('/api/overview').json()
    assert overview_a['business_count'] == 1 and overview_a['emissions_tco2e'] == pytest.approx(0.675)
    assert overview_b['business_count'] == 0 and overview_b['emissions_tco2e'] is None


# ---------------------------------------------------------------------------
# File security / health / production config
# ---------------------------------------------------------------------------

def test_upload_size_and_traversal_guards(auth_env, monkeypatch):
    make_client, factory = auth_env
    client = make_client()
    _register(client, 'files@example.com')
    bid = _business(client, 'Files Mill')

    monkeypatch.setattr(document_engine, 'MAX_UPLOAD_BYTES', 16)
    oversized = client.post('/api/documents/upload', data={'business_id': str(bid)},
                            files={'file': ('big.pdf', b'%PDF-' + b'x' * 64, 'application/pdf')})
    assert oversized.status_code >= 400
    monkeypatch.undo()

    traversal = client.post('/api/documents/upload', data={'business_id': str(bid)},
                            files={'file': ('../../evil.pdf', b'%PDF-ok', 'application/pdf')})
    assert traversal.status_code == 201, traversal.text
    with factory() as db:
        from backend.models.database_models import Document
        doc = db.get(Document, traversal.json()['id'])
        stored = Path(doc.stored_path).resolve()
        uploads_root = Path(document_engine.UPLOAD_DIR).resolve()
        assert str(stored).startswith(str(uploads_root))
        assert '..' not in Path(doc.stored_path).parts


def test_health_has_no_secrets_and_reports_components(auth_env):
    make_client, _factory = auth_env
    client = make_client()  # unauthenticated health must still work for probes
    body = client.get('/api/health')
    assert body.status_code == 200
    payload = body.json()
    assert payload['database'] == 'connected'
    assert payload['auth_required'] is True
    assert payload['models']['domain'] == 'steel'
    assert 'ocr_available' in payload
    assert 'password' not in body.text.lower() and 'token' not in body.text.lower()


def test_production_config_validation(monkeypatch):
    monkeypatch.setattr(config, 'IS_PRODUCTION', True)
    monkeypatch.setattr(config, 'REQUIRE_AUTH', False)
    with pytest.raises(RuntimeError):
        config.validate_production_config()
    monkeypatch.setattr(config, 'REQUIRE_AUTH', True)
    monkeypatch.setattr(config, 'COOKIE_SECURE', False)
    monkeypatch.setattr(config, 'CORS_ORIGINS', ['http://localhost:5173'])
    with pytest.raises(RuntimeError):
        config.validate_production_config()
    monkeypatch.setattr(config, 'COOKIE_SECURE', True)
    assert config.validate_production_config() == []


def test_security_headers_present(auth_env):
    make_client, _factory = auth_env
    client = make_client()
    response = client.get('/api/health')
    assert response.headers.get('X-Content-Type-Options') == 'nosniff'
    assert response.headers.get('X-Frame-Options') == 'SAMEORIGIN'  # app frames its own owner-checked documents
    assert response.headers.get('Referrer-Policy') == 'same-origin'


# ---------------------------------------------------------------------------
# Backup / restore / migration safety
# ---------------------------------------------------------------------------

def test_backup_and_restore_roundtrip(tmp_path):
    source_path = tmp_path / 'live.db'
    engine = create_engine(f'sqlite:///{source_path}')
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        seed_factors(db)
        db.add(Business(name='Backup Mill', sector='Textile', location='Indore'))
        db.commit()
    engine.dispose()

    backup_path = tmp_path / 'backups' / 'carbonlens-test.db'
    backup_database(source_path, backup_path)
    assert backup_path.exists()
    check = sqlite3.connect(backup_path)
    assert check.execute("SELECT COUNT(*) FROM businesses").fetchone()[0] == 1
    check.close()

    restored_path = tmp_path / 'restored.db'
    restore_database(backup_path, restored_path)
    check = sqlite3.connect(restored_path)
    names = [r[0] for r in check.execute("SELECT name FROM businesses")]
    check.close()
    assert names == ['Backup Mill']
    # Refuses silent overwrite.
    with pytest.raises(SystemExit):
        restore_database(backup_path, restored_path)


def test_schema_upgrade_preserves_existing_rows(tmp_path):
    """Old-shape businesses table gains Phase 5 columns; rows survive."""
    from backend.migrations import ensure_schema

    path = tmp_path / 'old.db'
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE businesses (id INTEGER PRIMARY KEY, name VARCHAR(200), sector VARCHAR(100), location VARCHAR(200))")
    conn.execute("INSERT INTO businesses VALUES (1, 'Old Mill', 'Textile', 'Indore')")
    conn.commit(); conn.close()

    engine = create_engine(f'sqlite:///{path}')
    actions = ensure_schema(engine)
    assert any('owner_user_id' in a for a in actions)
    check = sqlite3.connect(path)
    columns = {r[1] for r in check.execute("PRAGMA table_info(businesses)")}
    assert {'owner_user_id', 'manufacturing_process', 'production_unit'} <= columns
    assert check.execute("SELECT name, owner_user_id FROM businesses").fetchall() == [('Old Mill', None)]
    tables = {r[0] for r in check.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {'users', 'auth_sessions'} <= tables
    check.close()
    engine.dispose()
