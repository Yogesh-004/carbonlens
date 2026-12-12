"""Document object storage abstraction (Phase 5G).

Two backends, selected by ``STORAGE_BACKEND``:

- ``local`` (default): files under ``UPLOAD_DIR/<business_id>/`` — the exact
  pre-Phase-5 behaviour. Stored references are absolute filesystem paths.
- ``supabase``: private Supabase Storage bucket accessed through its
  S3-compatible SigV4-signed API. The database stores only the object key
  (``<business_id>/<uuid>_<safe_name>``); retrieval always goes through the
  owner-checked API handlers, which either stream bytes server-side or
  redirect to a short-lived signed URL. The S3 secret key never reaches the
  frontend.

Dispatch is by stored-reference shape, so legacy local rows keep working in
either mode: absolute paths are local objects, anything else is a key.
Extraction needs a real filesystem path (OCR subprocesses), so remote objects
are materialized to a temp file for the duration of processing only.
"""
from __future__ import annotations

import hashlib
import hmac
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx

from . import config

EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
# Presigned S3 URLs sign the query string, not a payload; AWS/Supabase require
# this literal in the canonical request instead of the empty-body hash.
UNSIGNED_PAYLOAD = "UNSIGNED-PAYLOAD"


def _hmac(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


def _signing_key(secret: str, date_stamp: str, region: str, service: str) -> bytes:
    k_date = _hmac(("AWS4" + secret).encode(), date_stamp)
    k_region = _hmac(k_date, region)
    k_service = _hmac(k_region, service)
    return _hmac(k_service, "aws4_request")


def canonical_request(method: str, path: str, query_params: dict, headers: dict,
                      payload_hash: str) -> tuple[str, str]:
    signed_headers = ";".join(sorted(headers))
    canonical_headers = "".join(f"{k}:{str(headers[k]).strip()}\n" for k in sorted(headers))
    canonical_query = "&".join(
        f"{quote(k, safe='-_.~')}={quote(str(v), safe='-_.~')}" for k, v in sorted(query_params.items())
    )
    canonical = "\n".join([method.upper(), path or "/", canonical_query, canonical_headers,
                           signed_headers, payload_hash])
    return canonical, signed_headers


def _authorization(method, url, access_key, secret, region, service, payload_hash,
                   extra_headers=None, now=None, include_content_hash=True) -> dict:
    parsed = urlsplit(url)
    now = now or datetime.now(timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    headers = {"host": parsed.netloc, "x-amz-date": amz_date}
    if include_content_hash:
        headers["x-amz-content-sha256"] = payload_hash
    if extra_headers:
        headers.update({k.lower(): v for k, v in extra_headers.items()})
    query = dict(item.split("=", 1) if "=" in item else (item, "")
                 for item in parsed.query.split("&") if item)
    canonical, signed_headers = canonical_request(method, parsed.path, query, headers, payload_hash)
    scope = f"{date_stamp}/{region}/{service}/aws4_request"
    string_to_sign = "\n".join([
        "AWS4-HMAC-SHA256", amz_date, scope,
        hashlib.sha256(canonical.encode()).hexdigest(),
    ])
    signature = hmac.new(_signing_key(secret, date_stamp, region, service),
                         string_to_sign.encode(), hashlib.sha256).hexdigest()
    authorization = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return {**headers, "Authorization": authorization}


class LocalStorage:
    name = "local"

    def __init__(self, root: Path | None = None):
        self.root = Path(root or config.UPLOAD_DIR)

    def save(self, key: str, content: bytes) -> str:
        target = self.root / key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return str(target)

    def get_bytes(self, key: str) -> bytes | None:
        path = Path(key) if Path(key).is_absolute() else self.root / key
        return path.read_bytes() if path.exists() else None

    def exists(self, key: str) -> bool:
        path = Path(key) if Path(key).is_absolute() else self.root / key
        return path.exists()

    def delete(self, key: str) -> None:
        path = Path(key) if Path(key).is_absolute() else self.root / key
        path.unlink(missing_ok=True)

    def signed_url(self, key: str, expires_seconds: int = 300) -> str | None:
        return None  # local files are streamed by the API, never exposed by URL


class SupabaseStorage:
    """Private-bucket S3-compatible client (SigV4 header signing)."""

    name = "supabase"

    def __init__(self, base_url=None, bucket=None, access_key=None, secret_key=None,
                 region=None, client: httpx.Client | None = None):
        self.base_url = (base_url if base_url is not None else config.SUPABASE_URL).rstrip("/")
        # The dashboard's S3 page shows the full endpoint
        # (https://<ref>.storage.supabase.co/storage/v1/s3). Accept it as-is
        # and build the object path exactly once; also accept the bare host.
        if self.base_url.endswith("/storage/v1/s3"):
            self.base_url = self.base_url[: -len("/storage/v1/s3")]
        self.bucket = bucket or config.SUPABASE_STORAGE_BUCKET
        self.access_key = access_key if access_key is not None else config.SUPABASE_S3_ACCESS_KEY
        self.secret_key = secret_key if secret_key is not None else config.SUPABASE_S3_SECRET_KEY
        self.region = region or config.SUPABASE_S3_REGION
        self._client = client

    def _url(self, key: str) -> str:
        return f"{self.base_url}/storage/v1/s3/{self.bucket}/{quote(key, safe='/')}"

    def _headers(self, method: str, url: str, payload_hash: str, extra=None) -> dict:
        return _authorization(method, url, self.access_key, self.secret_key,
                              self.region, "s3", payload_hash, extra)

    def _request(self, method: str, key: str, content: bytes | None = None,
                 extra_headers=None) -> httpx.Response:
        url = self._url(key)
        payload_hash = hashlib.sha256(content or b"").hexdigest()
        headers = self._headers(method, url, payload_hash, extra_headers)
        client = self._client or httpx.Client(timeout=30)
        try:
            return client.request(method, url, content=content, headers=headers)
        finally:
            if self._client is None:
                client.close()

    def save(self, key: str, content: bytes) -> str:
        response = self._request("PUT", key, content,
                                 {"content-type": "application/octet-stream"})
        if response.status_code >= 300:
            raise RuntimeError(f"Object storage PUT failed ({response.status_code}).")
        return key

    def get_bytes(self, key: str) -> bytes | None:
        response = self._request("GET", key)
        if response.status_code == 404:
            return None
        if response.status_code >= 300:
            raise RuntimeError(f"Object storage GET failed ({response.status_code}).")
        return response.content

    def exists(self, key: str) -> bool:
        return self._request("HEAD", key).status_code < 300

    def delete(self, key: str) -> None:
        self._request("DELETE", key)

    def signed_url(self, key: str, expires_seconds: int = 300, now=None) -> str:
        """Short-lived presigned GET URL (query-string SigV4)."""
        url = self._url(key)
        parsed = urlsplit(url)
        now = now or datetime.now(timezone.utc)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        scope = f"{date_stamp}/{self.region}/s3/aws4_request"
        params = {
            "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
            "X-Amz-Credential": f"{self.access_key}/{scope}",
            "X-Amz-Date": amz_date,
            "X-Amz-Expires": str(int(expires_seconds)),
            "X-Amz-SignedHeaders": "host",
        }
        canonical, _ = canonical_request("GET", parsed.path, params,
                                         {"host": parsed.netloc}, UNSIGNED_PAYLOAD)
        string_to_sign = "\n".join([
            "AWS4-HMAC-SHA256", amz_date, scope,
            hashlib.sha256(canonical.encode()).hexdigest(),
        ])
        signature = hmac.new(_signing_key(self.secret_key, date_stamp, self.region, "s3"),
                             string_to_sign.encode(), hashlib.sha256).hexdigest()
        query = "&".join(f"{quote(k, safe='-_.~')}={quote(str(v), safe='-_.~')}"
                         for k, v in sorted(params.items()))
        return f"{url}?{query}&X-Amz-Signature={signature}"


def get_storage() -> LocalStorage | SupabaseStorage:
    if config.STORAGE_BACKEND.strip().lower() == "supabase":
        return SupabaseStorage()
    return LocalStorage()


def is_object_key(stored_reference: str | None) -> bool:
    """Remote keys are relative; legacy local references are absolute paths."""
    if not stored_reference:
        return False
    path = Path(stored_reference)
    return not path.is_absolute()


@contextmanager
def materialize(stored_reference: str):
    """Yield a real filesystem Path for processing; cleans up temp files."""
    if not is_object_key(stored_reference):
        yield Path(stored_reference)
        return
    storage = SupabaseStorage()
    content = storage.get_bytes(stored_reference)
    if content is None:
        yield None
        return
    suffix = Path(stored_reference).suffix or ".bin"
    tmp_dir = Path(config.UPLOAD_DIR) / ".tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(delete=False, dir=tmp_dir, suffix=suffix)
    try:
        handle.write(content)
        handle.close()
        yield Path(handle.name)
    finally:
        try:
            handle.close()
        except Exception:
            pass
        Path(handle.name).unlink(missing_ok=True)
