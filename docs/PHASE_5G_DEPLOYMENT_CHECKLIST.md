# Phase 5G Deployment Checklist — Render Free + Supabase Free (PREPARE ONLY)

> **Superseded for Supabase/Render setup by the Phase 6B docs.** Use
> [`PHASE_6B_SUPABASE_SETUP.md`](PHASE_6B_SUPABASE_SETUP.md) and
> [`PHASE_6B_DEPLOYMENT_ENVIRONMENT.md`](PHASE_6B_DEPLOYMENT_ENVIRONMENT.md)
> as the current source of truth. The connection-mode and backup notes below
> have been corrected; this file remains as the original Phase 5G record.

Status: **not deployed.** No Render service, Supabase project, or account was
created in this phase; nothing was pushed. Work through this list only after
explicit user approval. Items marked ☐ need operator action/credentials.

## A. Prerequisites (operator)

- ☐ Approve host/account creation (Render + Supabase accounts, no payment method needed for free tiers — verify at signup).
- ☐ Decide the public demo hostname strategy (Render `*.onrender.com` subdomain is fine for a demo; custom domain optional).
- ☐ Confirm current free-tier limits on both dashboards (they change).

## B. Supabase project (operator, once approved)

- ☐ Create project (region nearest users); note project ref.
- ☐ Database: use the **shared session pooler** connection string (port 5432, user `postgres.<ref>`) for the app. The transaction pooler (6543) does not support the prepared statements the current code uses. Keep a **direct** string (5432) for manual dumps/administration if IPv6 is reachable. Store these only in Render env/password manager (never in git).
- ☐ Storage: create a **private** bucket named `documents` (matches
  `SUPABASE_STORAGE_BUCKET` default in code; adjust env if renamed).
- ☐ Storage settings: create S3 access key/secret pair for the project;
  confirm the S3 region value for `SUPABASE_S3_REGION` from project settings.
- ☐ Do **not** upload any existing local documents; demo data starts empty.

## C. Code/image (prepared in this phase, verify at build)

- ☑ `Dockerfile` binds `$PORT` (start + healthcheck), serves frontend+API
  same-origin, no `VOLUME` persistence assumptions, graceful SIGTERM via exec.
- ☑ `backend/requirements.txt` includes `psycopg[binary]`; SQLite default untouched.
- ☑ Storage abstraction with local default; `STORAGE_BACKEND=supabase` switches.
- ☐ First real `docker build` (or Render build log review): confirm image
  size vs free build limits; expect ≈650–900 MB installed.
- ☐ Confirm `/api/health` passes Render's health check path setting.

## D. Render service configuration (operator, once approved)

- ☐ Web service from the repo Dockerfile (no custom start command).
- ☐ Env vars: `APP_ENV=production`, `CARBONLENS_REQUIRE_AUTH=true`,
  `CARBONLENS_COOKIE_SECURE=true`, `DATABASE_URL=<supabase pooled URL>`,
  `STORAGE_BACKEND=supabase`, `SUPABASE_URL`, `SUPABASE_S3_ACCESS_KEY`,
  `SUPABASE_S3_SECRET_KEY`, `SUPABASE_STORAGE_BUCKET=documents`,
  `SUPABASE_S3_REGION=<copied from Storage → S3>`,
  `SUPABASE_SIGNED_URL_TTL_SECONDS=300`,
  `CORS_ORIGINS` unset or same-origin, `DOCUMENT_ALLOW_EXTERNAL=false`,
  `GEMINI_API_KEY` empty unless intentionally enabled.
- ☐ Health Check Path: `/api/health`.
- ☐ Deploy; watch first-boot logs (migrations + seed are idempotent).

## E. Demo account & data (operator, once approved)

- ☐ `DEMO_USER_PASSWORD=<chosen>` + `python -m tools.seed_demo_user` against
  the production DB (or register via the UI) — demo user only, never auto-seeded.
- ☐ Walk `docs/LIVE_DEMO_GUIDE.md` on the public URL; confirm demo records
  are labelled and isolated from any real account.
- ☐ Leave `CARBONLENS_CLAIM_CODE` unset unless legacy claiming is intended.

## F. Post-deploy verification

- ☐ Public URL loads over HTTPS; login/register works; cookie is HttpOnly+Secure.
- ☐ Upload a sample TEST bill → extract → confirm → carbon totals correct.
- ☐ Restart/redeploy the service → data persists (PostgreSQL + Storage).
- ☐ Backup drill: `tools/backup_db.py` is **SQLite-only** and does not work
  against PostgreSQL. Use `pg_dump`/`supabase db dump` into a scratch database
  for the DB, and copy private Storage objects separately; Free has no
  automatic backups.
- ☐ Confirm unavailable-by-design states render gracefully (TinyLlama off,
  scan OCR only if tesseract is later bundled).

## G. Known blockers / decisions still open

- Docker daemon unavailable in the preparation environment → first image
  build is unverified until step C runs on a Docker-capable machine/CI.
- S3 region value must be confirmed from the provisioned Supabase project.
- OCR-on-scans on free tier is marginal (see resource analysis): decide
  bundle-tesseract vs digital-PDF/manual-only demo.
- Free-tier sleep/cold-start behaviour should be accepted explicitly for the demo.

## Rollback

- Render: revert to the previous deploy commit in the dashboard.
- Database: schema additions are additive on an initially empty PG; rollback
  is redeploying the previous image. SQLite local data was never touched.
- Storage: objects already written remotely stay in the private bucket;
  switching `STORAGE_BACKEND` back to local only affects new uploads —
  export objects first if abandoning Supabase (documented in the plan).
