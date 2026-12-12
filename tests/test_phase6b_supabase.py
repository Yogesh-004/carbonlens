"""Phase 6B: Supabase storage/security readiness checks with no live project.

Live Supabase S3 calls require project credentials and stay an operator step;
these tests cover the signing algorithm (AWS known-answer vector), URL shape
and expiry, temp-file cleanup, delete/404 behaviour, and the guarantee that
credentials never appear in the frontend or a public bucket URL.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from backend import config, storage

ROOT = Path(__file__).resolve().parent.parent


def test_sigv4_presigned_url_known_answer_vector(monkeypatch):
    """Reproduce the AWS S3 presigned-GET example signature exactly."""
    supa = storage.SupabaseStorage(
        base_url="https://examplebucket.s3.amazonaws.com",
        bucket="documents",
        access_key="AKIAIOSFODNN7EXAMPLE",
        secret_key="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
        region="us-east-1",
    )
    monkeypatch.setattr(
        supa, "_url", lambda key: "https://examplebucket.s3.amazonaws.com/test.txt"
    )
    url = supa.signed_url("test.txt", expires_seconds=86400,
                          now=datetime(2013, 5, 24, tzinfo=timezone.utc))
    assert (
        "X-Amz-Signature=aeeed9bbccd4d02ee5c0109b86d86835f995330da4c265957d157751f604d404"
        in url
    )


def test_supabase_url_accepts_project_host_or_full_s3_endpoint():
    bare = storage.SupabaseStorage(
        base_url="https://project-ref.storage.supabase.co",
        bucket="documents", access_key="A", secret_key="S", region="ap-south-1")
    full = storage.SupabaseStorage(
        base_url="https://project-ref.storage.supabase.co/storage/v1/s3/",
        bucket="documents", access_key="A", secret_key="S", region="ap-south-1")
    expected = "https://project-ref.storage.supabase.co/storage/v1/s3/documents/7/bill.pdf"
    assert bare._url("7/bill.pdf") == expected
    assert full._url("7/bill.pdf") == expected


def test_signed_url_is_short_lived_private_and_well_formed():
    supa = storage.SupabaseStorage(
        base_url="https://project-ref.storage.supabase.co",
        bucket="documents",
        access_key="AKIAEXAMPLE",
        secret_key="super-secret-value",
        region="ap-south-1",
    )
    url = supa.signed_url("7/abc_bill.pdf", expires_seconds=120)
    parsed = urlsplit(url)
    query = parse_qs(parsed.query)

    assert parsed.path == "/storage/v1/s3/documents/7/abc_bill.pdf"
    assert "/object/public/" not in url
    assert "super-secret-value" not in url
    assert query["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert query["X-Amz-Expires"] == ["120"]
    assert query["X-Amz-SignedHeaders"] == ["host"]
    assert query["X-Amz-Signature"][0]
    assert "AKIAEXAMPLE" in query["X-Amz-Credential"][0]
    # Signature scope binds the project region and the s3 service.
    assert "/ap-south-1/s3/aws4_request" in query["X-Amz-Credential"][0]


def test_materialize_cleans_temp_file_on_success_and_error(tmp_path, monkeypatch):
    class FakeSupabase:
        def get_bytes(self, key):
            return b"%PDF-1.4 synthetic"

    monkeypatch.setattr(storage, "SupabaseStorage", lambda *a, **k: FakeSupabase())
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path)

    with storage.materialize("3/bill.pdf") as path:
        assert path is not None and path.exists()
        assert path.read_bytes() == b"%PDF-1.4 synthetic"
        first = path
    assert not first.exists()
    temp_dir = tmp_path / ".tmp"
    assert not temp_dir.exists() or not list(temp_dir.iterdir())

    with pytest.raises(RuntimeError):
        with storage.materialize("3/bill.pdf") as path:
            second = path
            raise RuntimeError("extraction failed")
    assert not second.exists()
    assert not temp_dir.exists() or not list(temp_dir.iterdir())


def test_supabase_delete_and_missing_object_via_mock_transport():
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url)))
        if request.method in {"GET", "HEAD"}:
            return httpx.Response(404)
        if request.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(200)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    supa = storage.SupabaseStorage(
        base_url="https://project-ref.storage.supabase.co",
        bucket="documents",
        access_key="AKIAEXAMPLE",
        secret_key="super-secret-value",
        region="ap-south-1",
        client=client,
    )

    supa.delete("3/bill.pdf")
    assert seen[0][0] == "DELETE"
    assert supa.get_bytes("3/bill.pdf") is None
    assert supa.exists("3/bill.pdf") is False
    # Delete is idempotent at the HTTP layer; the adapter does not invent a
    # public URL or expose credentials in request URLs.
    for method, url in seen:
        assert "super-secret-value" not in url
        assert method in {"DELETE", "GET", "HEAD"}


def test_production_validation_requires_complete_private_storage_config(monkeypatch):
    monkeypatch.setattr(config, "IS_PRODUCTION", True)
    monkeypatch.setattr(config, "REQUIRE_AUTH", True)
    monkeypatch.setattr(config, "COOKIE_SECURE", True)
    monkeypatch.setattr(config, "CORS_ORIGINS", ["https://carbonlens.example"])
    monkeypatch.setattr(config, "SESSION_TTL_DAYS", 7)
    monkeypatch.setattr(config, "STORAGE_BACKEND", "supabase")
    monkeypatch.setattr(config, "SUPABASE_URL", "")
    monkeypatch.setattr(config, "SUPABASE_S3_ACCESS_KEY", "")
    monkeypatch.setattr(config, "SUPABASE_S3_SECRET_KEY", "")
    monkeypatch.setattr(config, "SUPABASE_SIGNED_URL_TTL_SECONDS", 300)

    with pytest.raises(RuntimeError, match="SUPABASE_URL"):
        config.validate_production_config()

    monkeypatch.setattr(config, "SUPABASE_URL", "https://project-ref.storage.supabase.co")
    monkeypatch.setattr(config, "SUPABASE_S3_ACCESS_KEY", "AKIAEXAMPLE")
    monkeypatch.setattr(config, "SUPABASE_S3_SECRET_KEY", "secret")
    monkeypatch.setattr(config, "SUPABASE_SIGNED_URL_TTL_SECONDS", 604801)
    with pytest.raises(RuntimeError, match="604800"):
        config.validate_production_config()

    monkeypatch.setattr(config, "SUPABASE_SIGNED_URL_TTL_SECONDS", 300)
    assert config.validate_production_config() == []


def test_frontend_never_contains_backend_storage_credentials():
    forbidden = (
        "SUPABASE_S3_SECRET_KEY",
        "SUPABASE_S3_ACCESS_KEY",
        "SUPABASE_URL",
        "service_role",
    )
    candidates = [p for p in (ROOT / "frontend" / "src").rglob("*")
                  if p.is_file() and p.suffix in {".js", ".jsx", ".ts", ".tsx", ".json", ".css", ".html"}]
    candidates.append(ROOT / "frontend" / ".env.example")
    for path in candidates:
        text = path.read_text(encoding="utf-8", errors="ignore")
        for needle in forbidden:
            assert needle not in text, f"{needle} found in frontend file {path}"


def test_storage_source_never_builds_a_public_object_url():
    source = (ROOT / "backend" / "storage.py").read_text(encoding="utf-8")
    assert "/object/public/" not in source
    assert "get_public_url" not in source
    assert "SUPABASE_SERVICE_ROLE_KEY" not in source
