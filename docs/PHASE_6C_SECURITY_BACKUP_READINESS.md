# Phase 6C — Production Security & Backup Readiness

Status: **PASS with stated residuals.** Data API deny-all hardening was applied and re-audited, FastAPI ownership still works, a logical backup smoke test passed, synthetic records were identified (not deleted), and the production configuration was audited. No deployment or public exposure occurred.

No credentials, signed URLs, full object keys, or secret values are recorded here.

---

## 1. Data API exposure audit (before hardening)

SELECT-only catalog audit against the Session Pooler (`sslmode=require`):

| Finding | Before |
|---|---|
| App tables in `public` | 17 |
| RLS enabled | **0 / 17** |
| RLS forced | 0 |
| Policies in `public` | 0 |
| `anon` table grants | 17 tables / 51 privilege rows |
| `authenticated` table grants | 17 tables / 51 privilege rows |
| Schema `public` USAGE (`anon`/`authenticated`) | true / true |
| `postgres` schema-specific default ACLs | granted `anon`/`authenticated` |
| Public functions in `public` | 0 |
| Storage bucket `documents` | `public=false` (private) |
| Storage policies (`storage` schema) | 0 |

Interpretation: with RLS off and grants present, the Data API roles had a direct path to the tables if the Data API/`anon` key were exposed. The FastAPI app itself was unaffected (it connects as `postgres`), but defense-in-depth was missing.

Role facts: `anon`/`authenticated` exist with `bypassrls=false`; `service_role` exists with `bypassrls=true` and retains grants **by design** (it is Supabase's bypass role). The app does not use a service-role key; never create/expose one. `postgres` has `bypassrls=true` as the app/table-owner role.

## 2. Hardening implemented

Applied in **one transaction** via the Session Pooler as `postgres`:

- `ALTER TABLE ... ENABLE ROW LEVEL SECURITY` on all 17 `public` tables (**no policies** = deny-all for non-owner roles; **no FORCE**, so the owner app connection is unaffected).
- `REVOKE ALL` on all `public` tables and sequences from `anon`, `authenticated`, `PUBLIC`.
- `REVOKE ALL ON SCHEMA public FROM PUBLIC, anon, authenticated`.
- Schema-specific default privileges for creator `postgres` in `public`: revoked future table/sequence grants from `anon`, `authenticated`, `PUBLIC`.

Re-audit after hardening:

| Check | Result |
|---|---|
| RLS enabled | **17 / 17 PASS** |
| Policies | 0 (deny-all for non-owners) |
| `anon`/`authenticated` table grants | **0 / 0 PASS** |
| Schema USAGE for `anon`/`authenticated` | **false / false PASS** |
| `PUBLIC` grants on `public` schema (`aclexplode`, grantee=0) | **none PASS** |
| Sequence grants to `anon`/`authenticated`/`PUBLIC` | **0 PASS** |
| `postgres`→`public` default ACLs mention `anon`/`authenticated` | **no PASS** |
| Storage bucket private, storage policies | `public=false`, 0 policies **PASS** |

Residuals (documented, not hidden):

- Supabase CLI is not on PATH, so the dashboard **Data API master toggle / “Automatically expose new tables”** readout remains **BLOCKED**. Recommended belt-and-suspenders: Dashboard → Integrations → Data API → turn **Enable Data API OFF** (app unaffected) or at minimum disable automatic exposure.
- Managed default ACLs for creator `supabase_admin` in `public` still mention `anon`/`authenticated` (objects created by that managed role, not by the app's `postgres` role). The app creates objects as `postgres`, whose `public` defaults are now revoked; the dashboard toggle above covers the managed-creator residual.
- `service_role` retains bypass/grants by design. Mitigation is credential hygiene: never issue, store in the frontend, or log a service-role key.

## 3. FastAPI ownership after RLS — PASS

Live app test (synthetic users/business/document; storage object deleted after):

| Test | Result |
|---|---|
| Health | PASS (200, connected) |
| Register owner/stranger | PASS (201 / 201) |
| Owner business create | PASS (201) |
| Stranger business GET | **404 PASS** |
| Stranger business list scoped (excludes owner's) | PASS |
| Upload (relative object key persisted) | PASS |
| Stranger document download | **404 PASS** |
| Owner download redirect (302, signed, secret absent) | PASS |
| Owner signed download exact bytes | PASS |
| Storage cleanup | PASS (HEAD after DELETE = false) |

Conclusion: RLS deny-all for Data API roles does not weaken or break the FastAPI ownership boundary; FastAPI checks remain primary.

## 4. Backup & recovery procedure

### Smoke test performed — PASS

A logical dump was produced from the live database via libpq `PG*` environment (no connection string printed):

- Tool: PostgreSQL 18 `pg_dump` (custom format, `--no-owner --no-privileges`)
- Archive: `backups/carbonlens-phase6c-20261212-200521.dump` (416,773 bytes; `backups/` is Git-ignored)
- Verify: `pg_restore --list` rc=0, 605 archive entries, includes `emission_factors`
- Treat the dump as sensitive (contains password hashes): store encrypted/off-host; never commit (already ignored).

### Standard procedure (operator)

```powershell
# 1) Preflight counts (SELECT-only): tables=17, emission_factors=24 (+ app counts as needed).
# 2) Dump (custom format; use your local PG BIN on PATH or full path):
pg_dump --format=custom --no-owner --no-privileges --file backups/carbonlens-YYYYMMDD-HHMMSS.dump
#    with PG* env or a direct/pooler URI supplied locally -- never commit the URI.
# 3) Verify archive:
pg_restore --list backups/carbonlens-YYYYMMDD-HHMMSS.dump
# 4) Copy the dump + a manifest (timestamp, git HEAD, table/factor counts) to encrypted storage.
# 5) Storage objects are NOT in the DB dump: export the private `documents` bucket
#    separately with an S3-compatible client (list + sync to encrypted storage).
```

### Restore drill (requires separate approval; not executed in 6C)

1. Create a **scratch** database (never restore over production without explicit approval + fresh backup).
2. `pg_restore --no-owner --no-privileges --dbname=<scratch> <dump>` into the empty scratch DB.
3. Verify: 17 tables, `emission_factors`=24, orphan checks=0, timezone/session behavior, then app health/login against a scratch `DATABASE_URL`.
4. Rollback is redeploy of the previous app commit/image; schema changes remain additive. Do not use `--clean` against production as a rollback.

Cadence recommendation: backup before every schema/config change and at least daily while demo data matters; Free has no automatic backups/PITR.

## 5. Synthetic records — identified, cleanup proposed (not executed)

Current inventory (all users/businesses are synthetic verification records):

| Records | Count |
|---|---:|
| Users (`phase6%-%@example.com`) | 4 (all users) |
| Businesses owned by synthetic users | 2 (all businesses) |
| Sessions for synthetic users | 5 |
| Documents (synthetic) | 2 |
| Activities (synthetic) | 1 |
| Emissions (synthetic) | 1 |

Their Storage objects were already deleted by the verification flows (HEAD=false); document metadata rows remain.

Safe cleanup proposal (**requires separate approval + fresh backup**):

1. Dry-run: select synthetic user/business IDs by the email pattern above; confirm counts match this table; export the DB backup first.
2. In one transaction, delete in FK-safe order: `auth_sessions` → `calculation_history` → child business rows (`recommendations`, `implementations`, `finance_assessments`, `passports`, `investment_plans`, `equipment`, `production`) → `emissions` → `activities` → `document_line_items` → `documents` → `example_workspaces` → `businesses` → `users`, restricted to the synthetic IDs.
3. Verify counts = 0, seed factors still 24, health 200. Keep reference factors (never delete `emission_factors` seed rows).

No cleanup SQL was run in Phase 6C.

## 6. Production configuration audit

| Area | Result | Evidence |
|---|---|---|
| Dockerfile defaults | **PASS** | `APP_ENV=production`, auth required, secure cookie, serve frontend, non-root UID 10001, healthcheck on `$PORT` |
| Production validation simulation | **PASS** | With Supabase values + production overrides (HTTPS CORS example host, secure cookie), `validate_production_config()` accepted with no problems |
| Local test env as production | **FAIL (expected)** | `backend/.env.supabase` is a local profile: `APP_ENV=development`, `COOKIE_SECURE=false`, localhost CORS, relative `.runtime` upload dir. Render must override all of these. |
| Required Render env | **Documented** | `DATABASE_URL` (session pooler 5432), `APP_ENV=production`, `CARBONLENS_REQUIRE_AUTH=true`, `CARBONLENS_COOKIE_SECURE=true`, restrictive `CORS_ORIGINS` (never `*`), `STORAGE_BACKEND=supabase`, `SUPABASE_URL`, `SUPABASE_S3_ACCESS_KEY`, `SUPABASE_S3_SECRET_KEY`, `SUPABASE_STORAGE_BUCKET=documents`, `SUPABASE_S3_REGION=ap-southeast-1`, `SUPABASE_SIGNED_URL_TTL_SECONDS=300`, `UPLOAD_DIR=/data/uploads` |

## 7. Remaining limitations / next action

1. Dashboard: disable Data API (preferred) / automatic exposure — CLI readout **BLOCKED** without the Supabase CLI/access token.
2. `service_role` bypass remains by design; keep its key unissued/unexposed.
3. Managed `supabase_admin` default ACLs in `public` still grant Data API roles for objects created by that role; covered operationally by the dashboard toggle + app-creates-as-`postgres`.
4. Restore drill into a scratch DB not executed (needs separate approval to create a scratch database).
5. Synthetic-row cleanup not executed (proposal in §5).
6. No deployment/public exposure in this phase.

Stopped after Phase 6C readiness work. Next phase requires separate authorization.
