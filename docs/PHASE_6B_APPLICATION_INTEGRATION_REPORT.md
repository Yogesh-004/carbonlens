# Phase 6B — Supabase Application Integration Report

Status: **PASS** for the approved first-migration verification run.
Environment: `backend/.env.supabase` loaded with the established dotenv command. Local test profile (`APP_ENV=development`, `CARBONLENS_REQUIRE_AUTH=true`, `CARBONLENS_COOKIE_SECURE=false` for local HTTP, `STORAGE_BACKEND=supabase`). Only synthetic test data was created; the synthetic Storage object was deleted afterward.

No credentials, passwords, signed URLs, signatures, or full object keys are recorded below.

---

## Results

| # | Integration test | Result | Evidence |
|---|---|---|---|
| 1 | First startup + `/api/health` | **PASS** | HTTP 200, `database=connected`, `auth_required=true` (lifespan ran the approved migration + seed) |
| 2 | Owner registration | **PASS** | HTTP 201 |
| 3 | Session cookie | **PASS** | `cl_session` present with `HttpOnly` (local HTTP profile: `Secure` absent by design) |
| 4 | `/api/auth/me` after register | **PASS** | HTTP 200, authenticated |
| 5 | Session expiry (UTC) | **PASS** | Naive-UTC expiry; remaining TTL `604799.2s` (≈7 days); token hash length 64 |
| 6 | Logout | **PASS** | HTTP 200; subsequent `/me` unauthenticated |
| 7 | Owner login | **PASS** | HTTP 200 |
| 8 | Stranger registration | **PASS** | HTTP 201 (second synthetic account) |
| 9 | Business creation | **PASS** | HTTP 201 (owner-scoped synthetic business) |
| 10 | Manual activity create | **PASS** | HTTP 201 (`grid_electricity`, 1000 kWh, period 2025-04) |
| 11 | Emission calculation | **PASS** | Stored emission = **675.0 kg CO₂e** for 1000 kWh (expected) |
| 12 | Document upload (synthetic PDF) | **PASS** | HTTP 201 to private bucket |
| 13 | Object-key persistence | **PASS** | `documents.stored_path` is a relative `<business_id>/<uuid>_<safe_name>` key; not a URL/path |
| 14 | Storage HEAD on persisted key | **PASS** | Signed HEAD exists=true |
| 15 | Document extraction | **PASS** | HTTP 200; extracted electricity = **1200.0 kWh** |
| 16 | Owner download authorization | **PASS** | HTTP 302 redirect; `X-Amz-Expires=300`, signature present, secret absent, no public path |
| 17 | Signed URL download | **PASS** | HTTP 200; exact synthetic PDF bytes returned (1520 bytes, byte-for-byte match) |
| 18 | Foreign-user download | **PASS** | HTTP **404** (uniform denial; no signed URL minted for stranger) |
| 19 | Unsigned storage access | **PASS** | Direct unsigned GET HTTP **403** |
| 20 | Duplicate upload | **PASS** | Same bytes for same business → HTTP **409** |
| 21 | Second startup health | **PASS** | HTTP 200, database connected |
| 22 | Restart login | **PASS** | HTTP 200 |
| 23 | Restart persistence — business | **PASS** | Business present after restart |
| 24 | Restart persistence — document | **PASS** | Document metadata present after restart |
| 25 | Restart persistence — activity | **PASS** | Activity present after restart |
| 26 | Storage cleanup | **PASS** | Synthetic object deleted; signed HEAD exists=false |

Granular outcome: **26 PASS, 0 FAIL, 0 BLOCKED** for application integration (schema/index detail is in `PHASE_6B_MIGRATION_REPORT.md`).

## Notes and limitations

- **Local profile, not production:** `Secure` cookies and HSTS/CSP production posture were not exercised in this HTTP local profile. Production deployment must set `APP_ENV=production`, `CARBONLENS_REQUIRE_AUTH=true`, `CARBONLENS_COOKIE_SECURE=true`, and a restrictive `CORS_ORIGINS`.
- **Synthetic DB rows retained:** users/business/activity/document/emission rows created by this verification remain in Supabase (users=2, businesses=1, activities=1, documents=1, emissions=1 at catalog check). No DB deletion was authorized. The Storage object itself was deleted, so the retained synthetic document row points to a missing object; removing synthetic rows needs separate approval (no document-delete endpoint exists).
- **Signer clock:** fresh signed downloads passed with the synchronized workstation clock; keep NTP healthy in production (Render hosts are NTP-synced).
- **Bucket privacy:** unsigned (403) and prior public-URL (non-200) checks confirm the bucket/object is not publicly readable. Bucket policies were not changed.
- **Data API/RLS:** not applied in this migration step; see `PHASE_6B_SECURITY_REPORT.md` before any public exposure.

## Stopping condition

Stopped after verification. No migrations beyond the approved first startup, no commit/push/deploy, no plan change, no SQLite modification, and no existing-document modification occurred.
