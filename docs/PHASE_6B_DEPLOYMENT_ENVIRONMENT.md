# Phase 6B — Deployment Environment

Status: **environment specification prepared for a later Render Free Docker Web
Service.** No Render service, Docker Hub image, Supabase project or deployment
was created in this phase.

This document is the single source of truth for the production environment.
Values below are placeholders; real secrets belong only in Render's environment
settings or a local password manager.

---

## 1. Render service shape

| Setting | Value |
|---|---|
| Service type | Web Service |
| Runtime | Docker |
| Repository | `https://github.com/Yogesh-004/carbonlens` |
| Branch | `main` |
| Dockerfile | repository root `Dockerfile` |
| Region | choose the region closest to the Supabase project and the demo users |
| Instance type | Free |
| Health check path | `/api/health` |
| Start command | none (Dockerfile `CMD` uses `$PORT`) |
| Persistent disk | not required; PostgreSQL + object storage are external |
| Workers | 1 (Dockerfile default) |

The image builds the Vite frontend and serves it from FastAPI on the same
origin, so the session cookie is first-party. The container runs as UID 10001
(non-root) and has no database, uploads, `.env` or secrets baked in.

**Important:** the local image `carbonlens-msme:phase-5h` predates the Phase 6B
fixes (concurrent-startup lock, timezone-safe session TTL, presigned-URL
payload hash, endpoint normalization, upload orphan cleanup). Render builds
from the repository, so push the reviewed Phase 6B changes before deploying.
Do not deploy the old image expecting those fixes.

---

## 2. Supabase project and connection

Create the project manually as described in
`docs/PHASE_6B_SUPABASE_SETUP.md`.

### Recommended connection

Use the **shared pooler, session mode** (IPv4, port `5432`) for the Render
service:

```text
DATABASE_URL=postgresql://postgres.<project-ref>:<percent-encoded-password>@aws-<index>-<region>.pooler.supabase.com:5432/postgres
```

Why:

- Supabase's Free direct endpoint is IPv6-only unless the IPv4 add-on is
  purchased; the shared pooler is IPv4 on every plan.
- Session mode supports prepared statements and normal sessions, which the
  current SQLAlchemy/psycopg code and startup advisory lock need.
- The app pool is small (5 + 2 overflow), well below the Free limits.

Do **not** use the transaction pooler (`:6543`) with the current code. It does
not support prepared statements, and the code does not disable them.

Direct connection (only if IPv6 is available):

```text
DATABASE_URL=postgresql://postgres:<percent-encoded-password>@db.<project-ref>.supabase.co:5432/postgres
```

- Percent-encode reserved password characters.
- The app adds `sslmode=require` for non-local hosts when the URL omits it.
- For certificate verification, use `sslmode=verify-full` with the Supabase
  root certificate; the certificate must be present in the container. This is
  optional hardening, not the default.

---

## 3. Required environment variables

| Variable | Required | Format / example placeholder | Secret |
|---|---|---|---|
| `DATABASE_URL` | yes | `postgresql://postgres.<ref>:<password>@aws-<i>-<region>.pooler.supabase.com:5432/postgres` | yes |
| `APP_ENV` | yes | `production` | no |
| `CARBONLENS_REQUIRE_AUTH` | yes | `true` | no |
| `CARBONLENS_COOKIE_SECURE` | yes | `true` | no |
| `CARBONLENS_SESSION_TTL_DAYS` | recommended | `7` (1–30) | no |
| `CARBONLENS_SESSION_COOKIE` | optional | `cl_session` (default) | no |
| `CARBONLENS_COOKIE_SAMESITE` | optional | `lax` (default) | no |
| `CARBONLENS_SERVE_FRONTEND` | recommended | `true` | no |
| `CORS_ORIGINS` | recommended | `https://<service>.onrender.com` (never `*`) | no |
| `STORAGE_BACKEND` | yes | `supabase` | no |
| `SUPABASE_URL` | yes | `https://<ref>.storage.supabase.co` or full `/storage/v1/s3` endpoint | no |
| `SUPABASE_S3_ACCESS_KEY` | yes | Access Key ID from **Storage → S3** | yes |
| `SUPABASE_S3_SECRET_KEY` | yes | Secret Access Key from **Storage → S3** | yes |
| `SUPABASE_STORAGE_BUCKET` | yes | `documents` | no |
| `SUPABASE_S3_REGION` | yes | region copied from **Storage → S3** (e.g. `ap-south-1`) | no |
| `SUPABASE_SIGNED_URL_TTL_SECONDS` | recommended | `300` (1–604800) | no |
| `UPLOAD_DIR` | recommended | `/data/uploads` (temp extraction only) | no |
| `DOCUMENT_PROVIDER` | recommended | `local` | no |
| `DOCUMENT_ALLOW_EXTERNAL` | recommended | `false` | no |
| `GEMINI_API_KEY` | optional | empty for the demo | yes |
| `GEMINI_MODEL` | optional | `gemini-2.5-flash` | no |
| `CARBONLENS_CLAIM_CODE` | optional | empty on a fresh database | yes |
| `PORT` | Render | set automatically by Render | no |
| `FRONTEND_DIST` | image default | `/app/frontend/dist` | no |

Startup validation fails fast in production when:

- auth is not required;
- the cookie is not `Secure`;
- CORS contains `*`;
- the session TTL is outside 1–30 days;
- `STORAGE_BACKEND=supabase` is missing the URL/access key/secret;
- the signed-URL TTL is outside 1–604800 seconds.

The Dockerfile already sets `APP_ENV=production`,
`CARBONLENS_REQUIRE_AUTH=true`, `CARBONLENS_COOKIE_SECURE=true`,
`CARBONLENS_SERVE_FRONTEND=true` and `FRONTEND_DIST=/app/frontend/dist`.
Render only needs to supply the database/storage/CORS secrets and any overrides.

---

## 4. Startup sequence

1. Render builds the Docker image from `main`.
2. Container starts as UID 10001.
3. `config.validate_production_config()` runs.
4. `startup_lock(engine)` acquires a PostgreSQL session advisory lock.
5. `ensure_schema(engine)` creates missing tables/columns additively.
6. `seed_factors(db)` inserts/updates the reference factors idempotently.
7. The lock is released; uvicorn serves on `$PORT`.
8. Render polls `GET /api/health` and expects `status: healthy` and
   `database: connected`.

Two instances starting together are serialized: one performs the schema work,
the other observes it and no-ops. A crashed lock holder releases the lock when
its connection closes.

The first boot against a fresh Supabase database creates 17 tables. This is
expected; no local SQLite data is copied.

---

## 5. Supabase Free limits and operational impact

Verified from official Supabase documentation on 2026-12-12:

Sources:
- <https://supabase.com/pricing>
- <https://supabase.com/docs/guides/database/connecting-to-postgres>
- <https://supabase.com/docs/guides/database/connecting-to-postgres/pooling-and-limits>
- <https://supabase.com/docs/guides/platform/backups>

| Limit | Free value | Impact for the CarbonLens demo |
|---|---|---|
| Database size | 500 MB | Metadata for a small demo only; monitor usage, do not import bulk datasets. |
| File storage | 1 GB | Synthetic/demo documents only; the app caps uploads at 10 MB. |
| Egress | 5 GB | Document downloads and API responses; keep signed-URL TTL short and avoid repeated large downloads. |
| Cached egress | 5 GB | Basic CDN caching; not a substitute for the egress quota. |
| Max file upload | 50 MB | App limit is 10 MB, so below the platform cap. |
| Project inactivity | Paused after 1 week | A dormant demo becomes unavailable until restored in the dashboard. Schedule activity or accept the pause. |
| Automatic backups | **Not included** | Manual exports required; see the backup runbook. |
| PITR | Not included | No point-in-time recovery; daily/manual exports only. |
| Direct connections | 60 (Micro) | App uses 5 + 2 overflow; one instance is far below the limit. |
| Pooler connections | 200 (Micro) | App uses 7 client connections; comfortable. |
| Log retention | 1 day | Limited incident history; export important logs. |
| Active projects | 2 | Use one CarbonLens project; do not create extra projects accidentally. |
| Compute | Shared CPU / 500 MB RAM (Free) | Demo-scale only; no heavy OCR/model inference in the container. |

No upgrade or paid add-on is required or performed.

### Connection monitoring

If needed, run in the SQL Editor:

```sql
select usename, application_name, count(*)
from pg_stat_activity
group by usename, application_name
order by count(*) desc;
```

The app pool is 5 + 2; keep the total below the Free limits.

---

## 6. Backup and restore runbook (Free plan)

Free has **no automatic backups**. Do not treat the database as durable without
an export.

### Database

Use a direct connection or the Supabase CLI from a trusted machine:

```bash
pg_dump "$DIRECT_DATABASE_URL" --no-owner --no-privileges -Fc \
  -f carbonlens-$(date +%Y%m%d-%H%M%S).dump
```

or:

```bash
supabase db dump --db-url "$DIRECT_DATABASE_URL" -f carbonlens-backup.sql
```

Store the export off Supabase (encrypted local/cloud storage). Test a restore
into a scratch database, never over the production database.

### Storage

Database backups do **not** include Storage objects; only their metadata. Copy
the private `documents` bucket separately with an S3-compatible client or the
Supabase CLI, and keep the copy encrypted.

### Recovery

- Restore the database into a scratch project/database first.
- Verify table counts, users, businesses, documents and the 1000 kWh → 675 kg
  invariant.
- Only then promote/restore with explicit approval.

---

## 7. Operations

### Project paused

1. Open the Supabase dashboard.
2. Restore/unpause the project.
3. Wait for it to become healthy.
4. Check `/api/health` and log in.

A paused project is not a data-loss event by itself, but prolonged inactivity
is a demo availability risk.

### Key rotation

- **S3:** create a new access key pair in **Storage → S3**, update Render's
  `SUPABASE_S3_ACCESS_KEY` and `SUPABASE_S3_SECRET_KEY`, redeploy/restart,
  verify an upload/download, then revoke the old key.
- **Database password:** reset in **Settings → Database**, update
  `DATABASE_URL` (percent-encode), redeploy, verify health.
- **Claim code:** rotate by changing `CARBONLENS_CLAIM_CODE`; it only affects
  future claims.

### Logs

- Render logs: application startup, health, errors.
- Supabase logs: 1-day retention on Free; export if investigating an incident.
- Never log or paste full signed URLs or credentials.

### CORS

Set `CORS_ORIGINS` to the exact public Render origin. The frontend is served
same-origin, so CORS is only a safety boundary for cross-origin callers. `*`
is rejected in production.

---

## 8. Rollback

- **Render:** redeploy the previous commit/image from the dashboard.
- **Database:** schema changes are additive; rollback is a redeploy, not a
  destructive table rebuild. Do not run `DROP`/`TRUNCATE` as a rollback.
- **Storage:** objects already written remain in the private bucket. Switching
  `STORAGE_BACKEND=local` only affects new uploads; export objects first if
  abandoning Supabase.
- **Local SQLite:** untouched; it remains the local-development default.

---

## 9. Blockers before Render deployment

1. **Operator creates the Supabase project** and supplies credentials through
   the local secure environment/Render, never chat or Git.
2. **Push the reviewed Phase 6B fixes** (concurrent startup lock, session TTL,
   presigned-URL payload hash, endpoint normalization, upload cleanup) to
   `main`; Render must build that commit, not the old Phase 5H image.
3. Confirm the chosen Supabase region is reachable from the Render region and
   that the session-pooler URL works.
4. Confirm the bucket is private and the S3 region/endpoint values are copied
   correctly.
5. Disable the Data API or apply the RLS/revoke SQL.
6. Run the live storage checks (PUT/GET/HEAD/DELETE, owner/foreign, signed-URL
   expiry).
7. Decide the backup cadence and storage-object export method.
8. Accept Free-tier pausing and Render Free cold starts for the public demo.
9. Optional: custom domain, `GEMINI_API_KEY` decision, claim code decision.
10. Do not deploy until these are complete and the operator approves.
