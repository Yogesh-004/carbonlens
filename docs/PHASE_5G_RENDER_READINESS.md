# Phase 5G Render Readiness — Inspection Findings

Preparation only. No Render/Supabase service was created, no external account
was touched, nothing was pushed or deployed, and the production SQLite
database was not modified. Baseline at inspection: **106 backend tests passed**,
113 full checks (Phase 5 report).

## 1. Can the current Dockerfile run as one Render web service?

**Yes, with the Phase 5G adjustments described below (now applied).** The
existing multi-stage image already built the frontend and ran uvicorn behind
one origin. Gaps found and fixed in this pass:

| Requirement | Before Phase 5G | After Phase 5G |
|---|---|---|
| Listen on Render `$PORT` | Fixed `--port 8000` | `sh -c "exec uvicorn … --port ${PORT:-8000}"` |
| Health check on the right port | Hard-coded 8000 | `CMD-SHELL` reads `$PORT` |
| Persistent filesystem assumptions | `VOLUME ["/data"]` + SQLite defaults baked in | `VOLUME` removed; `DATABASE_URL`/storage injected by Render env (Supabase PG + Storage); container FS is disposable except temp extraction files |
| Graceful shutdown | uvicorn SIGTERM handling (exec form preserves signal delivery) | Retained — `exec` in the shell CMD keeps uvicorn as PID 1 |
| Frontend + API one origin | Backend serves `frontend/dist` when enabled | Retained (`CARBONLENS_SERVE_FRONTEND=true`, same-origin build) |
| Startup migrations | `ensure_schema` in lifespan | Retained; works on empty PostgreSQL (creates tables/adds columns) |
| CSP in production | Set when `APP_ENV=production` | Retained; `frame-ancestors 'self'` allows the app's own document preview |

`docker compose config` parses the updated compose file. **The Docker image
build itself could not be verified in this environment**: the Docker CLI is
installed but the daemon is not running (`dockerDesktopLinuxEngine` pipe
missing), so `docker build` fails at connect time — this is an environment
limitation, not an application result. Production startup was instead
verified with a real local uvicorn process bound via `$PORT` semantics and
the Phase 5 authenticated smoke flow (see the final report).

## 2. Backend startup on Render Free

- Command: the image `CMD` (Render should use the Dockerfile as-is; no custom
  start command, no second service).
- Single worker (`--workers 1`) — required for SQLite-era assumptions and
  sufficient on the free tier; PostgreSQL pooling is bounded (5 + 2 overflow).
- Lifespan: production-config validation (fails fast on auth-off/insecure
  cookies/wildcard CORS), additive migrations, factor seeding. All idempotent
  and safe on a fresh empty PostgreSQL.
- `/api/health` is unauthenticated and reports database/models/OCR/auth —
  use it as the Render health-check path.

## 3. Frontend serving

The Vite production build is copied into the image and served by FastAPI
(`StaticFiles`, mounted last so `/api/*` wins). `VITE_API_URL` is unset at
image build time, so production bundles call the same origin (`''` base);
local dev still targets `http://127.0.0.1:8000`. No second paid service.

## 4. Model loading on Render Free

Steel artifacts (≈5 MB total) load lazily from disk only when the steel
inference endpoints are hit; nothing trains at startup and startup does not
depend on sklearn being importable for ordinary pages (model status is
reported in `/api/health`). TinyLlama/Ollama is **not** in the image: the
local-model status endpoint reports unavailable and extraction falls back to
rules/OCR/manual entry (see resource analysis for OCR).

## 5. Environment variables Render must provide (never baked into the image)

Required: `DATABASE_URL` (Supabase pooled/transaction URL),
`APP_ENV=production`, `CARBONLENS_REQUIRE_AUTH=true`,
`CARBONLENS_COOKIE_SECURE=true`, `SUPABASE_URL`,
`SUPABASE_S3_ACCESS_KEY`, `SUPABASE_S3_SECRET_KEY`,
`STORAGE_BACKEND=supabase`.
Optional: `GEMINI_API_KEY`, `CARBONLENS_CLAIM_CODE`, `CORS_ORIGINS`
(same-origin default needs no CORS entries), `SUPABASE_STORAGE_BUCKET`,
`SUPABASE_SIGNED_URL_TTL_SECONDS`. Full template: `backend/.env.example`.

## 6. What was changed for Render readiness

- `Dockerfile`: `$PORT` binding (start + healthcheck), removed `VOLUME`,
  removed baked-in SQLite env defaults (host-injected instead).
- `docker-compose.yml`: `DATABASE_URL`/storage env passthrough with the
  previous SQLite volume defaults retained for local container runs.
- `backend/database.py`: dialect-aware engine (PostgreSQL normalization +
  bounded pool + TLS defaults); SQLite behaviour unchanged.
- `backend/storage.py` (new) + document-route integration: local/Supabase
  storage abstraction (see storage plan).
- `backend/requirements.txt`: added `psycopg[binary]` (PostgreSQL driver;
  imported only when the URL selects PostgreSQL).
- `tools/seed_demo_user.py` (new): operator-invoked demo account creation.

## 7. Remaining blockers before a real Render deployment

1. User approval + Render/Supabase account creation (explicitly out of scope here).
2. Docker image build verification on a machine with a running Docker daemon
   (or Render's build logs at deploy time).
3. Supabase project provisioning: database password/pooler URL, storage
   bucket creation (`documents`, private), S3 access/secret keys, and
   confirmation of the S3 region for SigV4 signing.
4. First-boot migration against the real (empty) PostgreSQL — already
   rehearsed against an isolated local PostgreSQL 18 cluster in tests.
5. Decision on OCR: bundle Tesseract into the image (+~30–60 MB, +startup
   assets) or accept PDF-text/manual entry only on the free tier.

See `PHASE_5G_DATABASE_STORAGE_PLAN.md`, `PHASE_5G_RESOURCE_ANALYSIS.md`,
and `PHASE_5G_DEPLOYMENT_CHECKLIST.md`.
