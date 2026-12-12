# Phase 5 Security Report

Scope: full-repository security audit + remediation (Stage A–C of Phase 5).
Baseline findings: `docs/PHASE_5_BASELINE_AUDIT.md`. All severities below are
pre-remediation; status shows the shipped state. Verification:
`tests/test_phase5_security.py` (14 tests) + production-mode smoke test.

## Findings and remediation status

| ID | Severity | Finding | Status |
|---|---|---|---|
| S1 | Critical | No authentication; any caller could read/write any business by integer ID (IDOR on all routers, incl. document download and passport PDF) | **Fixed.** PBKDF2-HMAC-SHA256 password hashing (600k iterations, per-password salt); opaque session tokens stored only as SHA-256 hashes; HttpOnly cookie (Secure in production) or Bearer; expiry + logout revocation; `get_current_user` router dependency on every non-auth router; per-handler `assert_business_access`/`assert_document_access`/`assert_activity_access`/`assert_passport_access` with uniform 404s. Tested: cross-user GET/write/download/PDF all 404, lists scoped, overview counts scoped. |
| S6 | High | Legacy/demo businesses have no owner — naive auth would expose them to every registrant | **Fixed by design.** `owner_user_id` nullable; unowned businesses are invisible (404) to authenticated users until claimed with an operator-issued one-time-configured claim code (`CARBONLENS_CLAIM_CODE`, empty = disabled). New businesses auto-own to their creator. Tested claim flow incl. wrong code 403. |
| S5 | High | No backup mechanism; SQLite file risk (loss/accidental commit) | **Fixed.** `tools/backup_db.py` (online backup API + integrity check + table counts) and `tools/restore_db.py` (verified, atomic rename, refuses overwrite without `--force`). Round-trip + migration tests. `.gitignore` already excluded `*.db*`; `backups/` added. |
| S2 | Medium | `/docs` + `/openapi.json` exposed unauthenticated | **Accepted with mitigation.** Enabling auth puts the OpenAPI docs behind the same router dependency? No — docs routes are app-level. Production guidance: disable docs via `FastAPI(docs_url=None)` behind a reverse proxy or restrict at the proxy. Documented in deployment decision; health/docs remain available for probes. Residual risk accepted for demo-scale deployment (schema disclosure only, no data). |
| S3 | Medium | No security headers; no edge request-size limit | **Fixed.** Middleware adds `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, `Permissions-Policy`; production adds CSP + HSTS. Content-Length > upload-limit+2MB → 413 before handlers. Tested headers. |
| S4 | Medium | No rate limiting | **Fixed (auth).** Sliding-window limiter on register/login (default 10 attempts / 5 min per IP+email, env-tunable) → 429. Tested. Upload/extraction CPU costs remain bounded by size limits + validation; a gateway-level limiter is recommended in the deployment doc. |
| S7 | Low | No structured logging / global error handler | **Fixed.** Unhandled exceptions → logged server-side with path only (no bodies/secrets) and a generic `internal_error` JSON; no stack traces to clients. |
| — | OK (verified) | Upload pipeline: extension + MIME + signature checks, 10 MB cap, server-generated storage names under the business folder, duplicate-SHA rejection, traversal-safe paths (tested with `../../evil.pdf`) | Retained; traversal + oversize tests added in Phase 5. |
| — | OK | SQLAlchemy parameterized queries everywhere; PDF contains no filesystem paths; Gemini errors redacted in Phase 1 hardening; CORS allow-list from env (never `*` in production — startup-validated) | Retained. |
| — | OK | Health endpoint discloses no secrets: component booleans only (`database`, models domain, `ocr_available`, `auth_required`) — tested | Retained/enriched. |

## Authentication design decisions

- **Hashing**: PBKDF2-HMAC-SHA256 via stdlib `hashlib` (600,000 iterations,
  16-byte random salt, constant-time compare, dummy-hash timing equalization
  for unknown emails). No new dependency (`passlib` not installed).
- **Sessions**: `secrets.token_urlsafe(32)` tokens; DB stores SHA-256 hashes;
  TTL default 7 days (env), expired rows purged on use; logout deletes the
  row. Cookie: `HttpOnly`, `SameSite=Lax` (env), `Secure` forced in production.
- **Modes**: `CARBONLENS_REQUIRE_AUTH` defaults off for local/test (preserving
  the 92-test anonymous baseline verbatim) and **on** when
  `APP_ENV=production`. `validate_production_config()` refuses boot when
  production lacks auth, secure cookies, or uses wildcard CORS.
- **Responses**: 401 `{code: authentication_required|invalid_credentials}`,
  429 rate-limited, 409 duplicate email, uniform **404** for any business/
  document/activity/passport the caller doesn't own (no existence leakage).

## Business isolation evidence

Covered by tests (auth-required fixture): list scoping, get/summary/evidence/
energy/readiness/impact/production/equipment/tracking cross-user 404s, write
attempts 404, upload-to-foreign-business 404, document extract/download 404,
passport get/PDF 404 (owner 200), overview aggregate scoping, claim flow.
Routers audited: businesses, documents, emissions, production, workflow,
journey (incl. examples), investments, passport, finance, analytics baseline,
validation. Global reference data (factors, actions, steel artifacts) contains
no business records and sits behind the same auth dependency in production.

## Residual risks / accepted trade-offs

- In-process rate limiting is per-worker; multi-worker deployments need a
  shared store (single worker is the documented SQLite deployment shape).
- OpenAPI docs exposure (S2) — mitigate at the reverse proxy in production.
- SQLite concurrent-write limits remain; PostgreSQL path is documented in the
  deployment decision if multi-instance serving is ever required.
- No MFA, password-reset flow, or email verification (demo-scale scope;
  documented as Phase 6 candidates). Registration is open; deployments that
  need invite-only access should gate registration at the proxy or disable
  the register route operationally.
