# Phase 6B — Storage Verification

Status: **verified with the real signing/adapter code, an AWS SigV4
known-answer vector, httpx mock transport, and route-level fake storage.**
No live Supabase bucket was used because the project/credentials do not exist
yet. Confidential MSME documents were not used; the test file was a synthetic
PDF.

---

## 1. Implementation inspected

| File | Behavior |
|---|---|
| `backend/storage.py` | `LocalStorage` (default) and `SupabaseStorage` (private S3-compatible bucket). SigV4 header signing for PUT/GET/HEAD/DELETE and query-string signing for presigned GET. `materialize()` downloads a remote object to a temporary file and removes it afterwards. |
| `backend/routes/documents.py` | Upload validates/digests, checks duplicates before a remote write, stores only the relative object key for Supabase, extracts through `materialize`, and mints a signed URL only after an owner check. |
| `backend/config.py` | `STORAGE_BACKEND`, `SUPABASE_URL`, `SUPABASE_S3_ACCESS_KEY`, `SUPABASE_S3_SECRET_KEY`, `SUPABASE_STORAGE_BUCKET`, `SUPABASE_S3_REGION`, `SUPABASE_SIGNED_URL_TTL_SECONDS`. |
| `backend/engines/document_engine.py` | Extension, size, MIME and file-signature validation; safe filename; SHA-256 digest. |
| `backend/security.py` | Uniform 404 ownership checks used before any document access. |

---

## 2. Test environment

- No external Supabase project.
- Real `SupabaseStorage` signing code against the AWS documented S3
  presigned-GET example.
- `httpx.MockTransport` for DELETE/GET/HEAD behavior.
- FastAPI `TestClient` with a fake remote storage object for the full
  upload → extract → owner download → foreign-user 404 path.
- PostgreSQL was used for the production document-key persistence check; see
  the database verification report.
- Synthetic PDF only (electricity bill; 1200 kWh).

---

## 3. Results

### 3.1 Synthetic PDF upload and object-key persistence

| Check | Result |
|---|---|
| Upload synthetic PDF | **201** |
| Stored reference for remote backend | `<business_id>/<uuid>_<safe_name>` |
| Stored reference is relative (not a server path) | **PASS** |
| Only the object key is persisted in PostgreSQL | **PASS** |
| Original bytes uploaded once to the fake bucket | **PASS** |
| Duplicate upload for the same business and SHA-256 | **409** |
| Local backend still stores an absolute path (default) | **PASS** |

The stored object key shape is deliberately not a URL and contains no bucket,
host, credentials or signature.

### 3.2 Extraction and temporary files

| Check | Result |
|---|---|
| Remote object materialized for extraction | **PASS** |
| Extraction returns 1200 kWh from the synthetic bill | **PASS** |
| Temporary file removed after successful extraction | **PASS** |
| Temporary file removed when extraction raises | **PASS** |
| `.tmp` directory empty after both cases | **PASS** |

`materialize()` uses `UPLOAD_DIR/.tmp` only for the duration of document
processing. In production the container filesystem is ephemeral; no original
is kept there.

### 3.3 Owner download and foreign-user denial

| Check | Result |
|---|---|
| Owner download | **302** redirect to a signed URL |
| Signed URL contains `X-Amz-Signature`, `X-Amz-Date`, `X-Amz-Expires` | **PASS** |
| Foreign user download | **404** |
| Foreign user caused a signed-URL mint | **No** (call counter unchanged) |
| Foreign user can distinguish document existence | **No** (uniform 404) |

Authorization happens before signing. The handler resolves the document and
asserts business ownership first; only then does it call `signed_url()`.

### 3.4 No public bucket URL

| Check | Result |
|---|---|
| Storage source contains `/object/public/` | **No** |
| Storage source calls `get_public_url` | **No** |
| Stored path is a URL | **No** |
| Frontend contains Supabase storage credentials | **No** |
| Signed URL is the only remote download mechanism | **PASS** |

A private bucket plus server-side S3 keys means there is no public object URL
to leak. The signed URL is a short-lived bearer token, not a public URL.

### 3.5 Signed-URL expiry

| Check | Result |
|---|---|
| `X-Amz-Expires=120` when requested | **PASS** |
| `X-Amz-Expires=300` default configuration | **PASS** |
| AWS SigV4 known-answer signature reproduced | **PASS** |
| TTL validation 1–604800 seconds | **PASS** |
| Live Supabase rejection after expiry | **Pending credentials** |

The known-answer test reproduces the AWS S3 presigned-GET example signature
exactly:

```text
aeeed9bbccd4d02ee5c0109b86d86835f995330da4c265957d157751f604d404
```

This required signing the canonical request with `UNSIGNED-PAYLOAD`, the
correct payload literal for a presigned GET. The previous implementation used
the empty-body SHA-256, which does not match the AWS/Supabase canonical
request and would have produced `SignatureDoesNotMatch` on a live signed
download. The fix and test are committed in the working tree.

### 3.6 Deletion and database consistency

| Check | Result |
|---|---|
| Adapter DELETE sends a signed DELETE and is idempotent | **PASS** |
| GET after DELETE returns `None` / 404 | **PASS** |
| Document delete endpoint exists | **No** (intentional; documents are evidence) |
| Upload cleanup if metadata commit fails | **PASS** (code path added) |
| Foreign-key delete behavior | PostgreSQL rejects inconsistent references |

The application intentionally exposes no document deletion endpoint. A private
object therefore remains until an operator deletes it or the bucket is
disposed of. The upload path now removes the just-written object/file if the
metadata commit fails, preventing a new orphan on a database error.

If a business/document is later deleted by an administrative SQL operation,
delete the corresponding object key from the bucket separately; there is no
cascade from PostgreSQL to object storage.

### 3.7 Endpoint/region handling

| Check | Result |
|---|---|
| Bare host accepted as `SUPABASE_URL` | **PASS** |
| Full dashboard endpoint `/storage/v1/s3` accepted | **PASS** |
| Trailing `/storage/v1/s3` stripped once, no double path | **PASS** |
| Signing scope uses the configured region | **PASS** |
| Wrong region would fail live signing | **Operator must copy it from the S3 page** |

The final object URL shape is:

```text
https://<project-ref>.storage.supabase.co/storage/v1/s3/<bucket>/<object-key>
```

Dashboard values must be copied from **Storage → S3**; `SUPABASE_S3_REGION`
is not always `us-east-1`.

---

## 4. Defects found and fixed

### 4.1 Presigned GET used the empty-body hash

- **Symptom:** the canonical request used
  `e3b0c442...` (SHA-256 of an empty body) instead of `UNSIGNED-PAYLOAD`.
- **Impact:** AWS/Supabase would compute a different signature; live signed
  downloads could fail with `SignatureDoesNotMatch`.
- **Fix:** use `UNSIGNED-PAYLOAD` for presigned GET.
- **Verification:** exact AWS known-answer signature; URL parameters and
  scope checked.

### 4.2 Full S3 endpoint produced a double `/storage/v1/s3` path

- **Symptom:** pasting the dashboard endpoint into `SUPABASE_URL` produced
  `/storage/v1/s3/storage/v1/s3/...`.
- **Fix:** normalize a trailing `/storage/v1/s3` in `SupabaseStorage`.
- **Verification:** bare host and full endpoint both produce the same object
  URL.

### 4.3 Orphan object on metadata commit failure

- **Symptom:** a remote PUT could succeed and the following `documents` insert
  could fail, leaving an unreachable object.
- **Fix:** on commit failure, roll back and delete the just-written remote
  object (or local file).
- **Verification:** code path reviewed; normal duplicate/upload flows pass.

---

## 5. Live Supabase checks still required

After the operator creates the project and supplies credentials:

1. PUT a synthetic PDF to the private `documents` bucket through the real
   Supabase S3 endpoint.
2. Confirm the object exists with HEAD/GET and that the bucket is private.
3. Extract it through the app and confirm 1200 kWh from the synthetic bill.
4. Download as the owner: confirm the 302 target is accepted by Supabase and
   returns the PDF.
5. Attempt the same document as a foreign account: confirm 404 and that no
   signed URL is minted.
6. Confirm the signed URL expires after `SUPABASE_SIGNED_URL_TTL_SECONDS` and
   then returns an authorization error.
7. Confirm no public `/object/public/` URL works for the object.
8. Delete a test object and confirm the adapter is idempotent.
9. Confirm POST/GET/HEAD/DELETE requests are signed with the correct region
   and that the secret never appears in logs or URLs.
10. Confirm storage egress and object count are visible in the Supabase usage
    dashboard.

---

## 6. Commands used

```powershell
.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider
# 123 passed (includes tests/test_phase6b_supabase.py and the Phase 5G
# PostgreSQL/storage regressions)

cmd /c run-tests.cmd
# 144 PASS / 0 FAIL / 0 BLOCKED
```

The Phase 6B storage tests cover the AWS known-answer vector, URL shape/expiry,
private/public URL absence, delete/404 behavior, temp-file cleanup on success
and error, production storage validation, and frontend secret absence.
