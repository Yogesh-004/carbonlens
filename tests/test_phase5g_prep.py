"""Phase 5G preparation regressions: PostgreSQL adapter, storage abstraction,
object ownership, PORT binding, optional-AI degradation and demo seeding.

No external service is contacted: PostgreSQL tests use a throwaway local
cluster when binaries exist, Supabase signing is verified against the AWS
known-answer vector, and storage HTTP is exercised via httpx MockTransport.
"""
import io
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend import config, storage
from backend.database import Base, engine_kwargs, get_db, normalize_database_url
from backend.engines import document_engine
from backend.main import app
from backend.models.database_models import Activity, AuthSession, Business, Document, User
from backend.seed import seed_factors

ROOT = Path(__file__).resolve().parent.parent


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


# ---------------------------------------------------------------------------
# PostgreSQL compatibility (adapter level; isolated cluster when available)
# ---------------------------------------------------------------------------

def test_postgres_url_normalization_and_pool_args():
    normalized = normalize_database_url('postgresql://user:pw@db.example.com:5432/carbonlens')
    assert normalized.startswith('postgresql+psycopg://')
    remote = engine_kwargs('postgresql://user:pw@db.example.com:5432/carbonlens')
    assert remote['pool_pre_ping'] is True and remote['pool_size'] == 5
    assert remote['connect_args'] == {'sslmode': 'require'}
    local = engine_kwargs('postgresql://user:pw@localhost:5432/carbonlens')
    assert 'connect_args' not in local
    sqlite_kwargs = engine_kwargs('sqlite:///./x.db')
    assert sqlite_kwargs == {'connect_args': {'check_same_thread': False}}
    assert normalize_database_url('sqlite:///./x.db') == 'sqlite:///./x.db'


def _pg_binaries():
    candidates = [shutil.which('initdb'), shutil.which('pg_ctl')]
    if all(candidates):
        return Path(candidates[0]).parent
    pg_root = Path('C:/Program Files/PostgreSQL')
    for version in sorted(pg_root.glob('*'), reverse=True) if pg_root.exists() else []:
        bindir = version / 'bin'
        if (bindir / 'initdb.exe').exists() and (bindir / 'pg_ctl.exe').exists():
            return bindir
    return None


@pytest.mark.skipif(_pg_binaries() is None, reason='No local PostgreSQL binaries available')
def test_postgresql_isolated_cluster_roundtrip(tmp_path):
    """Real isolated PostgreSQL: schema + models + a carbon calculation."""
    bindir = _pg_binaries()
    data_dir = tmp_path / 'pgdata'
    port = _free_port()
    log_path = tmp_path / 'pg.log'

    init = subprocess.run([str(bindir / 'initdb'), '-D', str(data_dir), '-U', 'postgres',
                           '--auth=trust', '--encoding=UTF8'],
                          capture_output=True, text=True, timeout=180)
    assert init.returncode == 0, init.stderr[-2000:]
    # Redirect to a file instead of capturing pipes: the daemonized server
    # inherits pipe handles and would block subprocess.run forever.
    with open(log_path, 'wb') as log_handle:
        start = subprocess.run([str(bindir / 'pg_ctl'), '-D', str(data_dir),
                                '-o', f'-p {port} -h 127.0.0.1', 'start'],
                               stdout=log_handle, stderr=log_handle, timeout=60)
    assert start.returncode == 0, log_path.read_text(encoding='utf-8', errors='replace')[-2000:]
    try:
        import psycopg
        deadline = time.time() + 30
        conn = None
        while time.time() < deadline:
            try:
                conn = psycopg.connect(f'host=127.0.0.1 port={port} dbname=postgres user=postgres', connect_timeout=2)
                break
            except Exception:
                time.sleep(0.5)
        assert conn is not None, 'isolated PostgreSQL did not accept connections'
        conn.autocommit = True
        conn.execute('CREATE DATABASE carbonlens_test')
        conn.close()

        from backend.migrations import ensure_schema, startup_lock
        from backend.engines import carbon_engine

        url = f'postgresql+psycopg://postgres@127.0.0.1:{port}/carbonlens_test'
        engine = create_engine(normalize_database_url(url), **engine_kwargs(url))
        try:
            ensure_schema(engine)
            factory = sessionmaker(bind=engine)
            with factory() as db:
                seed_factors(db)
                user = User(email='pg@example.com', password_hash='x' * 20)
                db.add(user)
                db.flush()
                business = Business(name='PG Mill', sector='Textile', location='Indore', owner_user_id=user.id)
                db.add(business)
                db.flush()
                activity = Activity(business_id=business.id, activity_type='grid_electricity',
                                    period='2025-04', quantity=1000, unit='kWh',
                                    confirmed=True, source_type='manual')
                db.add(activity)
                db.commit()
                result = carbon_engine.calculate_and_store(db, activity)
                assert result.status == 'calculated'
                assert result.kg_co2e == pytest.approx(675)
                assert db.scalar(select(Business.owner_user_id)) == user.id

                # Session TTL must not shift with the database server timezone.
                from backend import security
                token = security.create_session(db, user)
                session = db.scalar(select(AuthSession).where(
                    AuthSession.token_hash == security._hash_token(token)))
                remaining = (session.expires_at.replace(tzinfo=timezone.utc)
                             - datetime.now(timezone.utc)).total_seconds()
                assert 6.99 * 86400 < remaining <= 7 * 86400 + 120
                assert security.resolve_user(db, token) is not None
        finally:
            engine.dispose()

        # Two processes starting together must not race on CREATE TABLE.
        # The advisory lock serializes schema creation; the loser then sees the
        # completed schema and performs no work.
        conn = psycopg.connect(f'host=127.0.0.1 port={port} dbname=postgres user=postgres',
                               connect_timeout=2)
        conn.autocommit = True
        conn.execute('CREATE DATABASE carbonlens_concurrent')
        conn.close()
        concurrent_url = f'postgresql+psycopg://postgres@127.0.0.1:{port}/carbonlens_concurrent'
        barrier = threading.Barrier(2)
        outcomes: list = []
        lock = threading.Lock()

        def start_worker():
            worker_engine = create_engine(normalize_database_url(concurrent_url),
                                          **engine_kwargs(concurrent_url))
            try:
                barrier.wait(timeout=20)
                with startup_lock(worker_engine):
                    ensure_schema(worker_engine)
                with lock:
                    outcomes.append(True)
            except Exception as exc:  # pragma: no cover - failure detail
                with lock:
                    outcomes.append(exc)
            finally:
                worker_engine.dispose()

        workers = [threading.Thread(target=start_worker) for _ in range(2)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=90)
        assert outcomes == [True, True], outcomes
        check_engine = create_engine(normalize_database_url(concurrent_url),
                                     **engine_kwargs(concurrent_url))
        try:
            assert 'users' in inspect(check_engine).get_table_names()
        finally:
            check_engine.dispose()
    finally:
        with open(log_path, 'ab') as log_handle:
            subprocess.run([str(bindir / 'pg_ctl'), '-D', str(data_dir), '-m', 'fast', 'stop'],
                           stdout=log_handle, stderr=log_handle, timeout=60)


# ---------------------------------------------------------------------------
# Storage abstraction
# ---------------------------------------------------------------------------

def test_local_storage_roundtrip(tmp_path):
    local = storage.LocalStorage(tmp_path)
    key = local.save('7/doc.pdf', b'%PDF-data')
    assert Path(key).exists()
    assert local.get_bytes(key) == b'%PDF-data'
    assert local.exists(key) is True
    assert storage.is_object_key('7/doc.pdf') is True
    assert storage.is_object_key(str(tmp_path / 'x.pdf')) is False
    local.delete(key)
    assert local.exists(key) is False
    assert local.get_bytes(key) is None


def test_sigv4_known_answer_vector():
    """AWS documentation example (IAM ListUsers) must reproduce exactly."""
    headers = storage._authorization(
        'GET', 'https://iam.amazonaws.com/?Action=ListUsers&Version=2010-05-08',
        'AKIDEXAMPLE', 'wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY',
        'us-east-1', 'iam', storage.EMPTY_SHA256,
        extra_headers={'Content-Type': 'application/x-www-form-urlencoded; charset=utf-8'},
        now=datetime(2015, 8, 30, 12, 36, 0, tzinfo=timezone.utc),
        include_content_hash=False,
    )
    assert 'Signature=5d672d79c15b13162d9279b0855cfba6789a8edb4c82c400e06b5924a6f2b5d7' in headers['Authorization']


def test_supabase_client_signing_and_roundtrip_via_mock_transport():
    requests_seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests_seen.append(request)
        if request.method == 'GET':
            return httpx.Response(200, content=b'%PDF-remote')
        if request.method == 'HEAD':
            return httpx.Response(200)
        return httpx.Response(200)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    supa = storage.SupabaseStorage(
        base_url='https://proj.supabase.co', bucket='documents',
        access_key='AKIAEXAMPLE', secret_key='super-secret-value',
        region='us-east-1', client=client)
    key = supa.save('3/bill.pdf', b'%PDF-remote')
    assert key == '3/bill.pdf'
    assert supa.get_bytes(key) == b'%PDF-remote'
    assert supa.exists(key) is True
    for request in requests_seen:
        assert 'super-secret-value' not in str(request.url)
        assert request.headers.get('authorization', '').startswith('AWS4-HMAC-SHA256 Credential=AKIAEXAMPLE/')
    url = supa.signed_url(key, expires_seconds=120)
    assert 'X-Amz-Signature=' in url and 'X-Amz-Expires=120' in url
    assert 'super-secret-value' not in url


# ---------------------------------------------------------------------------
# Route-level storage + ownership (auth required, fake remote backend)
# ---------------------------------------------------------------------------

class _FakeSupabase:
    def __init__(self):
        self.objects = {}
        self.signed_calls = 0
        self.get_calls = 0

    def save(self, key, content):
        self.objects[key] = content
        return key

    def get_bytes(self, key):
        self.get_calls += 1
        return self.objects.get(key)

    def signed_url(self, key, expires_seconds=300):
        self.signed_calls += 1
        return f'https://storage.example.test/signed/{key}?sig=fake'


def _bill_bytes():
    data = io.BytesIO()
    doc = canvas.Canvas(data)
    for i, line in enumerate(['TEST Electricity bill', 'Invoice Number: TEST-5G-1',
                              'Billing Period: 2025-04', 'Billed Units: 1200 kWh',
                              'Energy Tariff: 8 INR/kWh', 'Total Amount INR: 10100']):
        doc.drawString(40, 800 - i * 30, line)
    doc.save()
    return data.getvalue()


@pytest.fixture
def remote_env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'REQUIRE_AUTH', True)
    monkeypatch.setattr(config, 'STORAGE_BACKEND', 'supabase')
    monkeypatch.setattr(document_engine, 'UPLOAD_DIR', tmp_path)
    fake = _FakeSupabase()
    monkeypatch.setattr(storage, 'SupabaseStorage', lambda *a, **k: fake)
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        seed_factors(db)

    def override():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override

    def make_client():
        return TestClient(app)

    try:
        yield make_client, fake, factory
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _auth_client(make_client, email):
    client = make_client()
    assert client.post('/api/auth/register', json={
        'email': email, 'password': 'remote-pass-123'}).status_code == 201
    return client


def test_remote_upload_extract_and_owner_only_download(remote_env):
    make_client, fake, factory = remote_env
    owner = _auth_client(make_client, 'owner5g@example.com')
    stranger = _auth_client(make_client, 'stranger5g@example.com')
    bid = owner.post('/api/businesses', json={
        'name': 'Remote Mill', 'sector': 'Textile', 'location': 'Indore'}).json()['id']

    uploaded = owner.post('/api/documents/upload', data={'business_id': str(bid)},
                          files={'file': ('bill.pdf', _bill_bytes(), 'application/pdf')})
    assert uploaded.status_code == 201, uploaded.text
    doc = uploaded.json()
    with factory() as db:
        stored = db.get(Document, doc['id']).stored_path
    assert stored.startswith(f'{bid}/')  # object key, not a server path
    assert not Path(stored).is_absolute()
    assert list(fake.objects) == [stored]

    extracted = owner.post('/api/documents/extract', json={'document_id': doc['id'], 'provider': 'local'})
    assert extracted.status_code == 200, extracted.text
    assert extracted.json()['extraction']['electricity_consumption_kwh'] == 1200

    # Stranger: no signed URL is minted, downloads are 404.
    signed_before = fake.signed_calls
    denied = stranger.get(f"/api/documents/{doc['id']}/original", params={'business_id': bid})
    assert denied.status_code == 404
    assert fake.signed_calls == signed_before

    allowed = owner.get(f"/api/documents/{doc['id']}/original", params={'business_id': bid}, follow_redirects=False)
    assert allowed.status_code == 302
    assert 'storage.example.test/signed' in allowed.headers['location']


# ---------------------------------------------------------------------------
# Render / container / optional AI / demo seed
# ---------------------------------------------------------------------------

def test_dockerfile_binds_render_port():
    dockerfile = (ROOT / 'Dockerfile').read_text(encoding='utf-8')
    assert '${PORT:-8000}' in dockerfile
    assert 'HEALTHCHECK' in dockerfile and '/api/health' in dockerfile
    assert not any(line.strip().startswith('VOLUME') for line in dockerfile.splitlines())
    assert 'frontend/dist' in dockerfile


def test_missing_optional_ai_degrades_gracefully():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)

    def override():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override
    try:
        client = TestClient(app)
        local = client.get('/api/local-model-status')
        assert local.status_code == 200
        body = local.json()
        assert 'available' in body  # False without a local Ollama server is a valid state
        health = client.get('/api/health').json()
        assert health['models']['textile_forecast'] is False
        assert isinstance(health['ocr_available'], bool)
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_demo_seed_script_is_idempotent_and_secret_free(tmp_path):
    db_path = tmp_path / 'demo.db'
    env = dict(os.environ)
    env.update({
        'DATABASE_URL': f'sqlite:///{db_path.as_posix()}',
        'DEMO_USER_EMAIL': 'demo@carbonlens.local',
        'DEMO_USER_PASSWORD': 'demo-password-123',
        'DEMO_BUSINESS_NAME': 'Demo Knits',
        'PYTHONPATH': str(ROOT),
    })
    cmd = [sys.executable, '-m', 'tools.seed_demo_user']
    first = subprocess.run(cmd, cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=180)
    assert first.returncode == 0, first.stderr[-1000:]
    second = subprocess.run(cmd, cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=180)
    assert second.returncode == 0, second.stderr[-1000:]

    assert b'demo-password-123' not in db_path.read_bytes()
    conn = sqlite3_connect(db_path)
    try:
        users = conn.execute("SELECT email, is_demo FROM users").fetchall()
        businesses = conn.execute("SELECT name, owner_user_id FROM businesses").fetchall()
    finally:
        conn.close()
    assert users == [('demo@carbonlens.local', 1)]
    assert businesses[0][0] == 'DEMO Demo Knits' and businesses[0][1] == 1


def sqlite3_connect(path):
    import sqlite3
    return sqlite3.connect(path)
