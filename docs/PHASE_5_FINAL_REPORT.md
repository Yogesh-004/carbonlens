# CarbonLens MSME — Phase 5 Final Report: Production Security, Deployment Readiness & GitHub Launch Preparation

Date: 11 December 2026. Baseline audit: `docs/PHASE_5_BASELINE_AUDIT.md`.
Baseline: 92 backend tests, 113 full checks. **No public deployment was
performed** (no infrastructure created, no costs incurred, nothing pushed) —
per brief §11, deployment execution requires explicit user approval after
reviewing `docs/PHASE_5_DEPLOYMENT_DECISION.md`. The repository is
deployment-ready pending that approval.

---

## 1. Baseline audit findings

See `docs/PHASE_5_BASELINE_AUDIT.md`: no authentication anywhere (critical
IDOR), implicit business ownership by client-supplied ID, no backup
mechanism, docs/OpenAPI exposed, no security headers or edge size limits,
no structured error handling; uploads/CORS/SQL practices were sound.
Git: `main` @ `3ef5462`, remote `Yogesh-004/carbonlens`, all Phase 1–4B work
uncommitted; no secrets/DBs/uploads tracked.

## 2. Existing functionality preserved

- All 92 pre-existing backend tests pass **unmodified**; all 20 Chromium
  workflows pass unchanged. Anonymous local mode (auth disabled by default
  outside production) preserves the exact pre-Phase-5 behaviour, including
  every API contract.
- No engine, model artifact, dataset, or calculation was changed.

## 3. Files modified

Backend: `backend/config.py` (auth/production config + startup validation),
`backend/security.py` (new: hashing, sessions, ownership helpers),
`backend/routes/auth.py` (new), `backend/main.py` (router protection,
security headers + size limit, global error handler, enriched health,
scoped overview, same-origin static serving), ownership checks in
`routes/businesses.py`, `documents.py`, `emissions.py`, `production.py`,
`validation.py`, `workflow.py`, `journey.py`, `investments.py`,
`passport.py`, `finance.py`, `analytics.py`; `models/database_models.py`
(`User`, `AuthSession`, `Business.owner_user_id`), `models/schemas.py`
(auth request schemas); `tools/backup_db.py` + `tools/restore_db.py` (new).
Frontend: `src/api.js` (credentialed fetch, same-origin prod base, auth
clients), `src/App.jsx` (auth gate, sign-out), `src/style.css` (gate layout).
Ops/docs: `Dockerfile`, `docker-compose.yml` (new), `backend/.env.example`,
`frontend/.env.example`, `.gitignore`, `README.md` (rewritten),
`docs/SETUP.md` (production section), `docs/ARCHITECTURE.md`,
`docs/LIVE_DEMO_GUIDE.md`, `docs/PHASE_5_*.md`, `docs/assets/*.png`.
Tests: `tests/test_phase5_security.py` (new, 14 tests).

## 4. API changes

Additive: `POST /api/auth/register|login|logout`, `GET /api/auth/me`,
`POST /api/auth/claim-business`; `GET /api/health` gains `environment`,
`auth_required`, `models{domain,textile_forecast:false}`, `ocr_available`
(existing keys kept). All other endpoints keep contracts; when auth is
required they return 401 (`authentication_required`) without a session and
uniform 404 for foreign businesses. Breaking-change note: with
`CARBONLENS_REQUIRE_AUTH=true`, anonymous access stops working by design —
that is the production requirement, and local/test mode is unaffected.

## 5. Database changes and migration safety

Additive only, applied automatically by the existing `ensure_schema`:
new `users` + `auth_sessions` tables and nullable
`businesses.owner_user_id`. Verified against a copy of the old schema:
existing rows preserved, owner NULL (invisible to authenticated users until
claimed with the operator claim code). No data deleted or reassigned.
Rollback: the new tables/column are inert for older code (nullable FK);
reverting the code change leaves them harmless. SQLite remains the default;
PostgreSQL migration is documented (not executed) in the deployment decision.

## 6. Authentication & business isolation evidence

PBKDF2-HMAC-SHA256 (600k iterations), hashed opaque session tokens in
HttpOnly cookies (Secure in production), 7-day expiry, logout revocation,
per-IP+email rate limiting (429 after 10 attempts/5 min). Every
business-scoped route asserts ownership (uniform 404); lists are scoped;
overview aggregates are scoped; document download/PDF are owner-checked.
Evidence: 14 new tests (register/login/logout/me, wrong password, expired
session purge, plaintext-free storage, rate limit, cross-user 404 matrix
incl. writes/uploads, passport+document ownership, claim flow, scoped
overview) plus a live production-mode smoke test (register → create →
activity → foreign-user 404) against a real uvicorn process.

## 7. Security test results

`tests/test_phase5_security.py`: **14 passed** — auth lifecycle, expiry,
hashing, rate limiting, isolation (reads/writes/uploads/documents/PDFs),
claim flow, scoped overview, oversized upload, `../` traversal containment,
header presence, production-config validation, backup/restore round-trip,
old-schema migration preserving rows. One real regression was caught and
fixed during verification: `X-Frame-Options` initially broke the app's own
owner-checked document preview iframe (cross-origin in dev); the header now
uses SAMEORIGIN and exempts that single owner-checked endpoint.

## 8. Backup and restore verification

`tools/backup_db.py` uses SQLite's online backup API (safe during writes),
verifies `PRAGMA integrity_check`, prints per-table counts.
`tools/restore_db.py` restores via backup API to a temp file, verifies, then
atomically renames; refuses silent overwrite. Round-trip tested
(create → backup → restore → records intact → overwrite refused).
Uploads directory backup remains an operator step (documented).

## 9. Deployment decision

See `docs/PHASE_5_DEPLOYMENT_DECISION.md`: single-origin container on a
small VM with a persistent volume is recommended (≈€4–8/mo class);
free/ephemeral tiers rejected for persistence reasons; frontend split-hosting
rejected unless the API host is persistent; PostgreSQL deferred with a
reversible plan. `Dockerfile` + `docker-compose.yml` are prepared and the
compose file parses; the image build could not run here because the Docker
daemon is not running in this environment (honest limitation — build on the
target host/CI). Production-mode behaviour was instead verified end-to-end
against a local uvicorn instance with auth enforced.

## 10. GitHub readiness

- README rewritten (problem/solution, five engines, screenshots, setup,
  auth/production, testing, limitations); `docs/ARCHITECTURE.md` and
  `docs/LIVE_DEMO_GUIDE.md` added; `docs/SETUP.md` gained the production
  section and agrees with the README.
- Screenshots in `docs/assets/` are genuine captures from the final
  verification run (dashboard desktop/mobile, recommendations, passport).
- `.gitignore` covers `.env*`, `*.db*`, uploads, backups, test artifacts;
  verified no secrets/DBs/uploads are tracked. Model artifacts
  (`models/*.joblib`, ≈5 MB) remain tracked in git — acceptable at this size;
  LFS noted as the future path only if artifacts grow.
- **Nothing was committed or pushed.** Working tree contains Phases 1–5;
  committing/pushing is the operator's explicit next step.

## 11. Tests before and after

- Before: 92 backend tests; 113 full checks.
- After: **106 backend tests passed** (92 unchanged + 14 new);
  `run-tests.cmd`: **127 PASS / 0 FAIL / 0 BLOCKED** (106 pytest + 20
  Chromium + restart) — final run
  `test-artifacts/run-/20261211-140737-cfe534/report.md`.
  Two intermediate runs (126/1) exposed and fixed the X-Frame-Options issue
  described in §7; no existing test was modified for Phase 5 other than the
  new security suite's own header expectation.
- Frontend production build: **passed** (per-page chunks; main ≈607 kB).

## 12. Actual verification results

- Full pytest: 106 passed. Full workflow: 127/127.
- Production-mode smoke (real uvicorn, auth enforced, isolated DB):
  health OK (auth_required true), unauthenticated 401, register 201,
  business+activity creation 201, foreign-user access 404.
- Docker: CLI present, daemon unavailable in this environment → image build
  not executed here; compose config parses. Recorded as a limitation, not a pass.
- Public URL: **none — not deployed** (awaiting approval/hosting decisions).

## 13. Screenshots

`docs/assets/dashboard-desktop.png`, `dashboard-mobile.png`,
`recommendations.png`, `carbon-passport.png` (copied from the genuine
verification run; the authenticated gate uses the same shell/theme).

## 14. Remaining limitations

- OpenAPI/Swagger UI remains reachable when auth is on (schema disclosure
  only; recommend proxy restriction in production).
- Open registration (no email verification/MFA/reset flow) — demo-scale scope.
- Rate limiting is in-process (single worker assumption, documented).
- SQLite concurrency ceiling; PostgreSQL path documented, not executed.
- Docker image build unverified in this environment (daemon down); startup
  behaviour verified equivalently via local uvicorn production-mode smoke.
- Ollama/TinyLlama and PaddleOCR remain optional host services; the app
  degrades gracefully and never claims they work where untested.

## 15. Cost summary

€0 spent in Phase 5. Recommended go-live: ≈€4–8/month VM-class hosting plus
optional domain registration (operator decision).

## 16. Recommended next steps (operator)

1. Review this report + `PHASE_5_DEPLOYMENT_DECISION.md`; pick host/domain.
2. Commit the Phase 1–5 tree and push to `origin/main` (review the diff first;
   confirm no `.env`/DB files are staged).
3. Provision the host, set production env (secrets only on the host), deploy
   via compose, run the LIVE_DEMO_GUIDE smoke against the public URL.
4. Schedule daily `tools/backup_db.py` + off-box copy; verify one restore.
5. Restrict `/docs` at the proxy; consider invite-only registration.
