# Phase 5 Deployment Decision

Status: **prepared, not deployed.** No public infrastructure was created and
no cost incurred in Phase 5; §11 of the brief requires explicit user approval
before provisioning. This document records the evaluated options, the
recommendation, and the exact steps/approvals needed to go live.

## What this application actually needs

| Requirement | Measured reality |
|---|---|
| Runtime | Python 3.12 FastAPI (sync SQLAlchemy) + React static build |
| State | SQLite file (KB–MBs at demo scale) + uploaded documents + generated PDFs (regenerated from DB rows) |
| Compute | CPU-light request handling; OCR is the heaviest path (tesseract/Paddle/Windows OCR subprocesses with timeouts); steel inference loads sklearn artifacts |
| Memory | Comfortable at 512 MB–1 GB; sklearn/joblib artifacts ≈5 MB on disk |
| Storage | Must be **persistent & backed up** — business records are the product |
| Concurrency | SQLite safe with one writer process; code assumes single worker |
| Optional extras | Gemini (API key), Ollama/TinyLlama (localhost model server), Tesseract binary — all degrade gracefully when absent |

## Options compared

| Option | Persistence | Fit | Verdict |
|---|---|---|---|
| Free PaaS tiers (Render/Railway/Netlify free-style) | Ephemeral FS on redeploy/restart; sleep/cold starts | Loses DB + uploads; TinyLlama/OCR impractical | **Reject** for anything beyond ephemeral demos |
| Split: static frontend (Netlify/Vercel) + API on same free tiers | Same persistence problem for the API/DB | CORS + cross-site cookies (`SameSite=None; Secure` required) | Reject unless the API host has persistent disks |
| Single small VM / container host with a persistent volume (e.g. Hetzner CX22-class, Lightsail, a DO droplet, or any Docker host) | Named volume for `/data` (DB + uploads) | Exact fit: one container serves API + built frontend same-origin; TLS via Caddy/Traefik/nginx; predictable €4–8/mo | **Recommended** |
| Managed PostgreSQL + multi-instance API | Durable, concurrent | Operationally heavier (migrations exist and are additive; SQLAlchemy is portable) | Defer until multi-user concurrency outgrows SQLite; plan in §PostgreSQL |

## Recommended architecture (single-origin container)

```
Internet ──HTTPS──► Reverse proxy (Caddy: automatic TLS)
                      │
                      ▼
              ┌───────────────────────────────┐
              │ app container (uvicorn x1)    │
              │ ├─ /api/*  FastAPI            │
              │ └─ /*      frontend/dist      │
              │ volumes: /data (db+uploads)   │
              │          /app/backups         │
              └───────────────────────────────┘
        cron: python -m tools.backup_db (daily, off-box copy)
```

- Prepared artifacts: `Dockerfile` (multi-stage node→python, healthcheck,
  non-ephemeral `/data` volume) and `docker-compose.yml` (auth on, secure
  cookies, single worker). Both parse (`docker compose config` verified);
  the image build itself could not run in this environment because the
  Docker daemon is not running here — build it on the target host or CI.
- Same-origin serving keeps session cookies first-party (`Lax`), avoiding
  cross-site cookie complexity; `CARBONLENS_SERVE_FRONTEND=true` +
  `FRONTEND_DIST=/app/frontend/dist` are set in the image.
- Production env (see `backend/.env.example`): `APP_ENV=production`,
  `CARBONLENS_REQUIRE_AUTH=true`, `CARBONLENS_COOKIE_SECURE=true`,
  session TTL, optional claim code, `CORS_ORIGINS` pinned to the public
  origin, `GEMINI_API_KEY` empty unless wanted, `DOCUMENT_ALLOW_EXTERNAL=false`
  by default in compose.
- Startup validation refuses insecure production configs (auth off, insecure
  cookies, wildcard CORS). Health: `GET /api/health` (DB, models, OCR, auth).
- TinyLlama/Ollama: run as a separate service only if wanted; the app
  already degrades to rules/OCR/manual entry when it is absent (503-free UX).
  Do not claim Ollama works on the host until installed and smoke-tested there.
- Backups: daily `tools/backup_db.py` to the mounted backups dir **plus an
  off-box copy** (volume snapshots/rsync); restore verified in tests
  (`tools/restore_db.py`). Uploads directory must be backed up with the DB.

## PostgreSQL path (documented, not executed)

Warranted when: multiple API workers/instances, sustained concurrent writes,
or >~50k businesses. The schema layer is portable (SQLAlchemy models,
additive migrations, no SQLite-specific SQL in engines except migrations'
DDL handling). Plan: provision PG → `DATABASE_URL=postgresql+psycopg://…` →
run `ensure_schema` → migrate data with a pgloader-style dump/restore →
re-run the full suite (calculation outputs are DB-agnostic and must match
exactly) → cut over with the SQLite file retained as rollback. Rollback at
any point = point `DATABASE_URL` back to the untouched SQLite file.

## Go-live checklist (needs user approval + credentials/cost sign-off)

1. Choose host + domain; approve estimated cost (≈€4–8/mo VM + domain).
2. Provision host, install Docker, clone repo at the approved commit.
3. Create production `.env` (secrets only on the host), set claim code if
   legacy data must be claimed; otherwise fresh DB + register demo account.
4. `docker compose up -d --build`; verify `https://<domain>/api/health`.
5. Register/login smoke; run the demo workflow from `docs/LIVE_DEMO_GUIDE.md`.
6. Schedule backups (cron + off-box copy) and verify one restore.
7. Only then announce the public URL. Until then: **not deployed**.

## Explicitly not done in Phase 5

No public URL was created, no paid service registered, no domain purchased,
nothing pushed to GitHub. The repository is deployment-ready pending the
user's host/account decisions above.
