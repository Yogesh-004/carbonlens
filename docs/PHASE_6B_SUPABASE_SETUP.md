# Phase 6B — Supabase Production Setup

Status: **prepared and verified locally; no Supabase project was created.**
The operator must create the project and keep credentials in a local secure
environment (or directly in Render's environment settings). Nothing in this
document is a real credential.

Verified source base: `8af3cec9f15bcc7b7e581b5c65b802ef3786900e` plus the
Phase 6B fixes described in the verification reports. Local SQLite remains the
default; no existing user/business data is migrated automatically.

---

## 1. What Supabase is used for

| Component | CarbonLens use |
|---|---|
| PostgreSQL | Production metadata: users, sessions, businesses, activities, emissions, documents, factors. |
| Storage (private bucket) | Uploaded PDF/JPG/PNG originals. Only the object key is stored in PostgreSQL. |
| S3-compatible API | Server-side PUT/GET/HEAD/DELETE and short-lived presigned GET URLs. |
| Supabase Auth / Data API / Realtime | **Not used.** The application has its own session auth and FastAPI ownership checks. |

The frontend never receives a Supabase key, service-role key, database URL or
S3 secret. It only calls the FastAPI origin.

---

## 2. Create the Free project (operator, manual)

1. Sign in at <https://supabase.com/dashboard>.
2. Select or create an organisation. The Free plan allows **2 active
   projects**; use only one for CarbonLens.
3. Click **New project**.
4. Set:
   - **Project name**: `carbonlens-msme` (or similar).
   - **Database password**: generate a long random password and store it in a
     password manager. It is shown only during creation. Special characters
     must be percent-encoded later in the URL.
   - **Region**: choose the region closest to the future Render region,
     subject to availability. Examples (verify in the dashboard):
     - Render Singapore → Supabase Singapore (`ap-southeast-1`).
     - Render Frankfurt → Supabase Frankfurt (`eu-central-1`).
     - Render Oregon/Ohio → a US Supabase region (`us-west-1` / `us-east-1`).
   - **Plan**: **Free**.
5. Click **Create new project** and wait for provisioning.
6. Note the **project ref** from the dashboard URL
   (`https://supabase.com/dashboard/project/<project-ref>`) or
   **Settings → General → Project ID**.

Do not create a second project or overwrite an existing one.

---

## 3. Database connection string

### 3.1 Recommended: shared pooler, session mode (IPv4)

The Free direct endpoint is IPv6-only unless the IPv4 add-on is purchased.
Render's default egress is IPv4, so use the **shared pooler in session mode**:

1. Open the project dashboard and click **Connect**.
2. Choose **Session pooler** (port `5432`).
3. Copy the URI. It has this shape:

```text
postgresql://postgres.<project-ref>:<percent-encoded-password>@aws-<index>-<region>.pooler.supabase.com:5432/postgres
```

4. Percent-encode reserved password characters (`@`, `:`, `/`, `?`, `#`, `&`,
   space, etc.) before putting the URL in `DATABASE_URL`.

Why session mode:

- It is IPv4 on every Supabase plan.
- It supports prepared statements, which the current SQLAlchemy/psycopg code
  uses.
- It supports normal PostgreSQL sessions and the startup advisory lock.

### 3.2 Direct connection (only if IPv6 is available)

```text
postgresql://postgres:<percent-encoded-password>@db.<project-ref>.supabase.co:5432/postgres
```

Use this for `pg_dump`/Supabase CLI backups and manual administration if your
network can reach IPv6. Do not assume Render can.

### 3.3 Do not use transaction mode with the current code

The shared transaction pooler uses port `6543` and does **not** support
prepared statements. The current psycopg configuration does not disable them.
Use session mode or direct. A future change could set
`prepare_threshold=None`, but that is not part of this phase.

### 3.4 SSL/TLS

The adapter automatically adds `sslmode=require` for any non-local PostgreSQL
host when the URL does not already contain an `sslmode`. This encrypts the
connection.

- `require` encrypts but does not verify the server certificate.
- For certificate verification, download the root certificate from
  **Settings → Database → SSL Configuration** and use
  `?sslmode=verify-full&sslrootcert=<path>`. The certificate is not bundled in
  the current image, so this is an optional hardening step, not the default.
- The exact live TLS handshake against Supabase is verified only after the
  project exists (see the database verification report).

---

## 4. Create the private storage bucket

1. Open **Storage** in the project dashboard.
2. Click **New bucket**.
3. Set:
   - **Bucket name**: `documents` (matches `SUPABASE_STORAGE_BUCKET`).
   - **Public bucket**: **OFF**.
4. Create the bucket.
5. Confirm the bucket is marked **Private**. Do not create public read or
   download policies.

The application stores objects under:

```text
<business_id>/<uuid>_<safe_filename>
```

Only that relative key is written to `documents.stored_path`. The original
file is never served from a public bucket URL. The owner-checked FastAPI
endpoint either streams a local file or redirects to a short-lived signed URL.

---

## 5. Create S3 access keys and read the endpoint/region

1. In the project dashboard, open **Storage → S3** (the S3 configuration page;
   the dashboard path is `/project/<ref>/storage/s3`).
2. Copy:
   - **Endpoint**: usually
     `https://<project-ref>.storage.supabase.co/storage/v1/s3`.
   - **Region**: the region shown on that page. This is **not always**
     `us-east-1`; copy the exact value.
3. Generate a server-side **access key**:
   - Copy the **Access Key ID** and **Secret Access Key** once.
   - The secret is shown only once.
   - These keys provide full S3 access to all buckets and bypass storage RLS.
     They are server-side secrets only.
4. Enter them only in Render's environment or a local password manager. Never
   put them in Git, the frontend, Docker build arguments, screenshots or chat.

`SUPABASE_URL` accepts either the bare host or the full endpoint. A trailing
`/storage/v1/s3` is stripped automatically:

```text
SUPABASE_URL=https://<project-ref>.storage.supabase.co
# or
SUPABASE_URL=https://<project-ref>.storage.supabase.co/storage/v1/s3
```

`SUPABASE_STORAGE_BUCKET=documents`.
`SUPABASE_S3_REGION=<region copied from the S3 page>`.
`SUPABASE_SIGNED_URL_TTL_SECONDS=300` (1–604800; 300 seconds is recommended).

---

## 6. Harden the Data API (important)

The app connects directly to PostgreSQL as the `postgres` role. It does **not**
use the Supabase Data API (PostgREST), `anon` key, `authenticated` role or
`service_role` key. New tables created in `public` can still receive default
grants for the Data API on some projects, so do one of the following.

### Option A — recommended: disable the Data API

1. Open **Integrations → Data API**.
2. Turn **Enable Data API** off.

With the Data API disabled, the auto-generated REST/GraphQL endpoints do not
respond, regardless of grants or RLS. The FastAPI application is unaffected.

### Option B — keep the Data API but deny access

In the **SQL Editor**, run the following after the application's first startup
has created the tables. This revokes Data API access and enables RLS with no
policies (deny-all for `anon`/`authenticated`):

```sql
-- Revoke table and sequence access for the public Data API roles.
do $$
declare r record;
begin
  for r in select tablename from pg_tables where schemaname = 'public'
  loop
    execute format('alter table public.%I enable row level security', r.tablename);
    execute format('revoke all on table public.%I from anon, authenticated', r.tablename);
  end loop;
end $$;

do $$
declare r record;
begin
  for r in select sequencename from pg_sequences where schemaname = 'public'
  loop
    execute format('revoke all on sequence public.%I from anon, authenticated', r.sequencename);
  end loop;
end $$;

-- New objects must not inherit public Data API grants.
alter default privileges for role postgres in schema public
  revoke all on tables from anon, authenticated;
alter default privileges for role postgres in schema public
  revoke all on sequences from anon, authenticated;
```

Also disable **Automatically expose new tables** in the Data API settings.

RLS with no policies denies every request from those roles. It does **not**
replace the application's ownership checks, which remain enforced in FastAPI.
Do not connect the application as `anon` or `authenticated`.

The `service_role` key bypasses RLS and is not used by this project. Do not
create, store or expose it.

### Storage policies

Do not add public storage policies. The bucket is private, and the application
uses S3 access keys server-side. A signed URL skips the storage policy check
because Storage already authorised URL creation; CarbonLens performs its own
owner check before minting the URL.

---

## 7. Environment variable mapping

Use these names exactly. Values are placeholders; never commit real values.

| Variable | Required | Format / source | Secret |
|---|---|---|---|
| `DATABASE_URL` | yes | Session-pooler URI from **Connect → Session pooler**; password percent-encoded | yes |
| `APP_ENV` | yes | `production` | no |
| `CARBONLENS_REQUIRE_AUTH` | yes | `true` | no |
| `CARBONLENS_COOKIE_SECURE` | yes | `true` (HTTPS only) | no |
| `CARBONLENS_SESSION_TTL_DAYS` | recommended | `7` (1–30) | no |
| `CARBONLENS_SERVE_FRONTEND` | recommended | `true` (same-origin) | no |
| `CORS_ORIGINS` | recommended | `https://<service>.onrender.com` (never `*`) | no |
| `STORAGE_BACKEND` | yes | `supabase` | no |
| `SUPABASE_URL` | yes | `https://<project-ref>.storage.supabase.co` (or full S3 endpoint) | no |
| `SUPABASE_S3_ACCESS_KEY` | yes | Access Key ID from **Storage → S3** | yes |
| `SUPABASE_S3_SECRET_KEY` | yes | Secret Access Key from **Storage → S3** | yes |
| `SUPABASE_STORAGE_BUCKET` | yes | `documents` | no |
| `SUPABASE_S3_REGION` | yes | Region copied from **Storage → S3** | no |
| `SUPABASE_SIGNED_URL_TTL_SECONDS` | recommended | `300` (1–604800) | no |
| `UPLOAD_DIR` | recommended | `/data/uploads` (temp extraction only) | no |
| `DOCUMENT_PROVIDER` | recommended | `local` | no |
| `DOCUMENT_ALLOW_EXTERNAL` | recommended | `false` | no |
| `GEMINI_API_KEY` | optional | empty for the demo | yes |
| `CARBONLENS_CLAIM_CODE` | optional | empty on a fresh database | yes |
| `PORT` | Render | set automatically by Render | no |
| `FRONTEND_DIST` | image default | `/app/frontend/dist` | no |

Startup validation refuses to boot a production instance when auth, secure
cookies, CORS, session TTL or Supabase storage configuration is unsafe.

---

## 8. First start and verification (after credentials exist)

The application runs schema creation and factor seeding under a PostgreSQL
advisory lock, so simultaneous starts cannot race on `CREATE TABLE`.

1. Start the service (Render later, or locally with the same env).
2. Watch the logs for schema actions and no errors.
3. Check:

```bash
curl -sS https://<service>/api/health
```

Expected key fields:

```json
{
  "status": "healthy",
  "database": "connected",
  "environment": "production",
  "auth_required": true
}
```

4. Register a test account, create a test business, upload a synthetic PDF,
   extract it, confirm it, and verify the owner can download it while a second
   account receives `404`.
5. In the bucket, confirm the object key is
   `<business_id>/<uuid>_<safe_name>` and the bucket remains private.
6. Confirm the document row stores only the relative object key, not a public
   URL.
7. Confirm the owner download is a `302` to a URL containing
   `X-Amz-Signature`, `X-Amz-Date` and `X-Amz-Expires`, and that no public
   `/object/public/` URL is produced.

The detailed expected results are in
`docs/PHASE_6B_DATABASE_VERIFICATION.md` and
`docs/PHASE_6B_STORAGE_VERIFICATION.md`.

---

## 9. Do not do these

- Do not make the bucket public.
- Do not put Supabase keys, the database URL or the service-role key in the
  frontend or Git.
- Do not use the service-role key as an application credential.
- Do not use transaction mode (`:6543`) with the current prepared-statement
  configuration.
- Do not run destructive SQL (`DROP`, `TRUNCATE`, `DELETE`) against the
  production database without a backup and explicit approval.
- Do not copy the local SQLite database into Supabase or auto-migrate existing
  users/businesses. Production starts empty; legacy/demo rows are not exposed
  to new accounts.
- Do not create a second Supabase project or overwrite an existing one.
- Do not upgrade the plan or enable paid add-ons in this phase.

---

## 10. Rollback

- Application: redeploy the previous Render commit/image.
- Database: schema changes are additive; there is no destructive migration.
  A production rollback is a redeploy, not a table rebuild.
- Storage: objects already written stay in the private bucket. Switching
  `STORAGE_BACKEND=local` only affects new uploads; export objects first if
  abandoning Supabase.
- Local SQLite: never touched by this phase. Keep it as the local default.
