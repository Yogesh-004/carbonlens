# Phase 6D — Final Deployment Readiness

Status: **READY pending operator confirmations below.** No Render deployment or public exposure was performed.

No credentials, signed URLs, full object keys, or secret values are recorded here.

---

## 1. Data API disabled in Supabase — SQL deny-all PASS; dashboard toggle BLOCKED

Evidence available from this workstation:

| Check | Result |
|---|---|
| Supabase CLI (`supabase`) availability | **BLOCKED** — not on PATH; no access token in environment (`SUPABASE_ACCESS_TOKEN` unset) |
| REST probes without a valid app key | Inconclusive by design: gateway returns 401 (`No API key found` / `Invalid API key`) before PostgREST; the app intentionally stores no anon key to test with |
| SQL-level Data API deny-all (Phase 6C, re-verified by catalog audit) | **PASS** — RLS 17/17, no policies, `anon`/`authenticated` grants 0, schema USAGE false, `postgres`→`public` defaults revoked |

Operator confirmation still required (30 seconds in dashboard): **Integrations → Data API → Enable Data API OFF** (preferred), or at minimum disable *Automatically expose new tables*. The application does not use PostgREST/GraphQL Data API, `anon`, `authenticated`, or `service_role` keys, so disabling it does not affect CarbonLens.

Residual by design: `service_role` has `BYPASSRLS` and retains grants; keep its key unissued/unexposed. Managed `supabase_admin` default ACLs for `public` still exist for objects created by that role; the dashboard toggle covers this residual.

## 2. PostgreSQL backup restoration (isolated scratch) — PASS

- Source dump: `backups/carbonlens-phase6c-20261212-200521.dump` (custom format, Git-ignored).
- Scratch: one uniquely named `carbonlens_scratch_<8hex>` database was created in the same cluster, restored, verified, and **dropped** (remaining=0).
- Full-database restore first failed on managed `realtime` objects (`permission denied to set parameter "log_min_messages"`); recovery is therefore scoped to the application schema, which is the documented procedure:
  `pg_restore --schema=public --no-owner --no-privileges --exit-on-error`.
- Scoped restore result: **PASS** — tables=17, factors=24, RLS-enabled=17, orphans=0; counts users=4, businesses=2, documents=2, activities=1, emissions=1 (as dumped).
- App health against the restored scratch DB: **PASS** (HTTP 200, database connected).
- Scratch cleanup: **PASS** (dropped with `WITH (FORCE)`; no scratch databases remain).

## 3. Synthetic record cleanup — INVENTORY DONE; deletion BLOCKED pending approval

Identified synthetic records (all current users/businesses):

| Records | Count |
|---|---:|
| Users (`phase6%-%@example.com`) | 4 |
| Businesses (synthetic-owned) | 2 |
| Sessions | 5 |
| Documents | 2 |
| Activities | 1 |
| Emissions | 1 |

Their Storage objects were already deleted during verification (HEAD=false). **No DB rows were deleted in Phase 6D.**

**Approval requested:** reply explicitly approving synthetic-row cleanup (or “keep”) before any deletion. Approved procedure when granted: fresh backup → dry-run ID counts by the email pattern → one FK-safe transaction deleting sessions, child business rows, emissions, activities, line items, documents, workspaces, businesses, then users (never `emission_factors`) → verify counts zero + health. See `PHASE_6C_SECURITY_BACKUP_READINESS.md` §5.

## 4. Storage backup and recovery — PASS (round-trip); LIST BLOCKED

Round-trip with only newly created test objects:

| Step | Result |
|---|---|
| PUT original + HEAD | PASS |
| GET exact (45 bytes, SHA match) | PASS |
| Local backup copy under `backups/storage-phase6d/` (Git-ignored) | PASS |
| Unsigned GET denial | PASS (403) |
| DELETE original (HEAD=false) | PASS |
| Restore PUT from local backup + HEAD | PASS |
| Restored GET exact (SHA match) | PASS |
| Restored signed download (200, exact, secret absent) | PASS |
| Delete restored object (HEAD=false) | PASS |
| S3 LIST prefix after cleanup | **BLOCKED** (HTTP 403 for this S3 key; cleanup evidence is HEAD=false for both test keys) |

Note: DB dumps do not include Storage objects; the production runbook must export the private `documents` bucket separately (object GET/PUT round-trip proven above). The S3 key used by the app does not need bucket-list permission for normal upload/download flows.

## 5. Production environment + HTTPS cookies — PASS (simulation)

| Check | Result |
|---|---|
| Production validation simulation (Supabase values + production overrides) | **PASS** (accepted, no problems) |
| `APP_ENV=production`, auth required, secure cookie config | **PASS** |
| Cookie header attributes | **PASS** — `cl_session`, `HttpOnly`, `Secure`, `SameSite=lax`, `Max-Age=604800` |
| Dockerfile production defaults | **PASS** (production env, non-root, `$PORT`, healthcheck) |

Render must still supply the production values documented in `PHASE_6B_DEPLOYMENT_ENVIRONMENT.md` (session-pooler `DATABASE_URL`, `STORAGE_BACKEND=supabase`, `SUPABASE_*` with region `ap-southeast-1`, restrictive `CORS_ORIGINS`, `/data/uploads`). The local `backend/.env.supabase` development profile must not be copied to Render as-is.

## 6. Final Git commit and push

Focused regression suite and staged-diff secret scan were run before committing (see commit result in the operator report). Ignored artifacts excluded: `backend/.env.supabase`, `backups/` (DB dump + storage copy), `.runtime/`, SQLite DBs/uploads.

## Overall readiness

| Gate | Status |
|---|---|
| Data API SQL deny-all | **PASS** |
| Data API dashboard toggle confirmation | **BLOCKED** (operator 30-second dashboard check) |
| Backup restore (scratch, public schema) | **PASS** |
| Storage backup/recovery round-trip | **PASS** (LIST-objects permission BLOCKED, not required by app flows) |
| Production env/HTTPS cookies | **PASS** (simulation; Render values still to be entered by operator) |
| Synthetic cleanup | **BLOCKED pending explicit approval** (inventory ready) |
| Git commit/push | **See §6 / operator report** |

Recommended go/no-go: confirm the dashboard Data API toggle, decide synthetic cleanup, enter Render production env vars, then deploy. No deployment was performed in Phase 6D.
