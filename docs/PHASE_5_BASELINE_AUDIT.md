# Phase 5 Baseline Audit (pre-modification)

Date: 11 December 2026. Baseline this session: **92 backend tests passed**;
full verification 113 PASS (Phase 4B). No Phase 5 code had been changed when
this audit was written. Git: branch `main`, single commit `3ef5462`, remote
`origin https://github.com/Yogesh-004/carbonlens.git`; the working tree carries
all Phase 1–4B work uncommitted on top of that commit (no commits were made in
Phases 1–4B, per their execution rules).

## A. Backend

- **Routes**: FastAPI routers in `backend/routes/` (businesses, documents,
  emissions, factors, validation, production, analytics, investments, passport,
  finance, workflow, journey + health/overview in `main.py`). ~57 OpenAPI paths
  (Phase 1 inventory). **Authentication status: none.** No user/session concept;
  every route trusts client-supplied `business_id`/document/activity/passport
  identifiers. Several routes already check relationship consistency
  (document↔business, activity↔business, recommendation↔business, passport
  prefill linkage) but nothing proves the caller owns the business — classic IDOR.
- **Business identification**: integer `business_id` in paths/bodies/queries;
  selected business is a frontend localStorage value.
- **Database access**: SQLAlchemy 2 sessions via `get_db`; parameterized ORM
  queries throughout (no string SQL except migrations' DDL). `main.lifespan`
  runs `migrations.ensure_schema` + `seed_factors`.
- **File upload/download**: `POST /api/documents/upload` validates extension +
  MIME intent + `%PDF`/image signatures and a 10 MB cap (`MAX_UPLOAD_BYTES`),
  stores under `backend/uploads/<business_id>/` with server-generated names;
  duplicate SHA rejected per business. Download
  `GET /api/documents/{id}/original` checks document↔business match but not caller identity.
- **PDF generation**: ReportLab in `passport_engine.build_pdf`; served from the
  stored passport payload; route exists at `/api/passport/{id}/pdf` and alias
  `/api/reports/{id}`. PDF contains no filesystem paths (document IDs/hashes only).
- **Environment**: `backend/config.py` (dotenv from `backend/.env`, sane
  defaults), `GEMINI_API_KEY` optional, Ollama via env in `tinyllama_engine`/
  `document_providers`, `CORS_ORIGINS` env-driven, `DATABASE_URL` env-driven
  (default SQLite file), `UPLOAD_DIR` env-driven.
- **CORS**: explicit origin allow-list (localhost:5173 defaults), no wildcard.
- **Error handling**: domain errors raise `HTTPException` with `{code,message}`
  details; document errors are redacted (secret-free messages, tested Phase 1);
  no global unhandled-exception handler (FastAPI default 500 body — no traceback
  in responses, but also no structured logging).
- **Logging**: effectively none beyond uvicorn access logs; no request IDs.
- **Middleware**: CORS only. No security headers, no request-size guard at the
  edge (upload handler reads at most limit+1 bytes itself), docs endpoints
  (`/docs`, `/openapi.json`) exposed in all modes.

## B. Frontend

- No authentication assumptions: no token storage, no login UI; `api.js`
  `request()` sends no credentials and parses `{detail}` errors.
- API base: `VITE_API_URL` env, default `http://127.0.0.1:8000`.
- Session handling: business selection in `localStorage`
  (`carbonlens.business`); no protected routes (state-based shell, all pages
  reachable); error banner via `ErrorNote`; build is a standard Vite SPA.
- Workflows call every endpoint unauthenticated — Phase 5 auth must therefore
  be **off by default in local/test mode** and on in production config, or the
  113-check baseline breaks.

## C. Database

- SQLite via SQLAlchemy; 15 tables (Phase 1 inventory) including `businesses`,
  `documents`, `activities`, `emissions`, `emission_factors`, `production`,
  `equipment`, `investment_plans`, `passports`, `recommendations`,
  `implementations`, `finance_assessments`, `calculation_history`,
  `example_workspaces`, `document_line_items`.
- Foreign keys declared on Activity/Document/Production/Equipment/etc. to
  `businesses.id`; SQLite FK enforcement depends on connection pragmas
  (migrations rebuild uses `PRAGMA foreign_keys`); most integrity is enforced
  in route/engine checks.
- **Ownership model today**: implicit — whoever supplies a `business_id`.
  No `owner_user_id` anywhere.
- **Migrations**: `backend/migrations.py` additive-safe (create missing tables,
  `ALTER TABLE ADD COLUMN`, table rebuild only to relax NOT NULL, rows copied).
  New columns/tables are backward compatible by construction.
- **Backups**: none existed pre-Phase 5. SQLite file copying while open is
  unsafe; the online backup API (`sqlite3.Connection.backup`) is the safe route.
- **Concurrency**: SQLite WAL not explicitly enabled; single-process assumption
  holds for the demo; multi-worker/multi-instance would need care (or PostgreSQL).

## D. Deployment

- Backend startup: `uvicorn backend.main:app` (see docs/SETUP.md; port 8000).
  Frontend: Vite dev (5173) locally; production = static build (`dist/`).
- Persistent state required: SQLite file, `backend/uploads/`, generated
  passports are DB rows (PDF regenerated on demand). Ephemeral filesystems
  (typical free tiers) would lose data on redeploy/restart — **not suitable**.
- Runtime needs: Python 3.12 venv deps (fastapi, sqlalchemy, pydantic,
  reportlab, pymupdf, Pillow, scikit-learn/joblib for saved-model inference);
  steel artifacts total ≈4.9 MB, reference data pack is small (repo data ≈7.6 MB).
- TinyLlama/Ollama: optional local runtime (`tools/infer_steel` subprocess or
  `CARBONLENS_ML_PYTHON` fallback); steel inference needs sklearn in the serving
  interpreter. PDF text extraction works without OCR; scanned-image OCR needs
  Tesseract/PaddleOCR/Windows OCR — none are pip-installed here
  (`pytesseract`/`easyocr`/`paddleocr` absent; local OCR uses system
  tesseract if present, else Windows OCR on this dev machine).
- Gemini: optional API-key feature (503 without key).
- HTTPS: required for secure cookies in production; terminate at a reverse
  proxy or platform TLS; same-origin serving (backend serves `dist/`) keeps
  cookies first-party.

## E. GitHub / repository

- Remote `origin` = `github.com/Yogesh-004/carbonlens.git`, branch `main`,
  one commit (`3ef5462 first commit`); Phases 1–4B are uncommitted modifications
  plus new docs/tests (see git status).
- `.gitignore` already excludes `.env`, `*.db*`, `backend/uploads/`,
  `node_modules/`, `dist/`, `test-artifacts/`, `.venv/` — verified:
  `git ls-files` shows **no** `.env`, `.db`, uploads, or credential files tracked;
  only `backend/.env.example` + `frontend/.env.example` templates.
  Tracked binaries: `models/*.joblib` (2 files, ≈4.9 MB total — acceptable in git;
  LFS unnecessary at this size, documented for future growth).
- `backend/.env` (dev machine) is untracked — must never be committed (Phase 5
  does not commit anything; presentation commits are a user decision).
- README: accurate but MVP-era (v0.3 framing, no screenshots/architecture links);
  `docs/SETUP.md` exists and is mostly accurate. Phase 5 rewrites both.
- `backend/.env.example` exists and is secret-free (needs auth/prod additions).

## Severity summary (feeds PHASE_5_SECURITY_REPORT.md)

| # | Finding | Severity |
|---|---|---|
| S1 | No authentication; any caller can read/write any business by ID (IDOR across all routers incl. document download + PDF) | Critical |
| S2 | `/docs` + `/openapi.json` exposed unauthenticated in every mode | Medium |
| S3 | No security headers; no edge request-size limit (upload handler self-limits reads) | Medium |
| S4 | No rate limiting (auth endpoints don't exist yet; upload/extraction are CPU-heavy) | Medium |
| S5 | No backup mechanism; SQLite file in repo tree risks accidental loss/commit | High (data) |
| S6 | Legacy demo businesses have no ownership concept — naive auth could expose all demo data to every registrant | High |
| S7 | No structured logging / global error handler | Low |
| S8 | Upload validation, signature checks, path generation, CORS allow-list, redacted errors | OK (verified) |

## Phase 5 plan (stages per brief)

A: this audit. B: auth (PBKDF2 password hashing, hashed opaque sessions in
HttpOnly cookies, register/login/logout/me, claim-code for legacy businesses,
`CARBONLENS_REQUIRE_AUTH` — default off locally, forced on in production) +
per-route ownership via `backend/security.py` helpers, 404-uniform responses.
C: security headers, upload size guard, production validation at startup,
health endpoint enrichment, backup/restore tools + tests. D: production
config, Dockerfile/compose artifacts, deployment decision (no public deploy
without user approval). E: README/ARCHITECTURE/SETUP/.gitignore/.env.example/
LIVE_DEMO_GUIDE + genuine screenshots. F: full verification incl. new
auth/isolation/security tests and an authenticated demo-workflow test.
