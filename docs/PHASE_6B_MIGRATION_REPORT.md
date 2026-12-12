# Phase 6B — Approved First Supabase Migration Report

Status: **PASS — first additive migration executed and verified.**
The operator explicitly approved this first migration only. No destructive SQL was run, local SQLite was not selected or touched, and no commit/push/deploy occurred.

- Project ref: `oivzhjvdcluugmievjtf`
- Connection: Session Pooler, port `5432`, `sslmode=require` (injected by the app engine for remote hosts)
- Mechanism: existing FastAPI lifespan startup in `backend/main.py` → `startup_lock(engine)` → `ensure_schema(engine)` + `seed_factors(db)`
- Env file: `backend/.env.supabase` (Git-ignored; values never printed)

---

## 1. Pre-migration safety checks (all PASS)

Docs read before execution: `PHASE_6B_SUPABASE_SETUP.md`, `PHASE_6B_DATABASE_VERIFICATION.md`, `PHASE_6B_SECURITY_REPORT.md`. Code inspected: `backend/migrations.py`, `backend/database.py`, `backend/main.py` (plus models/seed/security/storage/documents for verification).

| Check | Result | Evidence |
|---|---|---|
| Additive-only mechanism | **PASS** | PostgreSQL path uses `Base.metadata.create_all` for missing tables and `ALTER TABLE ... ADD COLUMN` for missing columns; SQLite-only rebuild is explicitly skipped for non-SQLite. No `DROP`/`TRUNCATE`/overwrite path runs on PostgreSQL. |
| Target project ref | **PASS** | Session-pooler username matches `postgres.oivzhjvdcluugmievjtf` (value not reproduced beyond the operator-supplied ref) |
| Session Pooler port 5432 + TLS | **PASS** | Host is a `.pooler.supabase.com` endpoint, port `5432`; engine injects `sslmode=require`; client `ssl_in_use=true` |
| `pg_stat_ssl` at precheck | **PASS** | `ssl=true`, `version=TLSv1.3`, cipher present, `bits=256` (supersedes earlier `ssl=false` observations) |
| SQLite not selected | **PASS** | Configured dialect is `postgresql`/`psycopg`; storage backend is `supabase` |
| Public schema empty before migration | **PASS** | `information_schema.tables` count for `public` was `0` |

## 2. Execution

The existing startup mechanism was invoked once through the application lifespan (FastAPI `TestClient` context) under the established dotenv command:

```powershell
.venv\Scripts\python.exe -m dotenv -f backend\.env.supabase run -- .venv\Scripts\python.exe <verification script>
```

`backend/main.py:34-37` serializes `ensure_schema` + `seed_factors` inside `startup_lock`. No second migration implementation was introduced and no application code was changed for this migration.

## 3. Database verification

| Check | Result | Evidence |
|---|---|---|
| Application tables created | **PASS** | **17** tables in `public`: activities, auth_sessions, businesses, calculation_history, document_line_items, documents, emission_factors, emissions, equipment, example_workspaces, finance_assessments, implementations, investment_plans, passports, production, recommendations, users |
| Indexes | **PASS** | `pg_indexes` count = **24** (17 PK + 7 unique). Note: an initial SQLAlchemy-inspector count reported 7 because it excludes PK/unique constraint indexes; direct catalog verification is authoritative. |
| Constraints | **PASS** | PK constraints = **17**, unique constraints = **7**, FK constraints = **19**. Required FKs verified present (7/7 sampled): businesses.owner_user_id→users, documents.business_id→businesses, activities.business_id→businesses, activities.document_id→documents, emissions.activity_id→activities, emissions.factor_id→emission_factors, auth_sessions.user_id→users. Required uniques verified (users.email, auth_sessions.token_hash, documents(business_id,sha256), emission_factors.factor_id). |
| Seed/reference data | **PASS** | `emission_factors` rows = **24** after first startup; unchanged after second startup |
| Integrity | **PASS** | Orphan checks = **0** (documents→businesses, activities→businesses, emissions→activities, sessions→users); `SELECT 1` PASS |
| Timezone | **PASS** | Database timezone = `UTC` |
| Session expiry UTC | **PASS** | Latest session `expires_at` is naive UTC; remaining TTL measured `604799.2s` (≈7 days); stored token hash length = 64 |
| Advisory locking | **PASS** | `pg_try_advisory_lock` returned `false` while held and `true` after release |
| Second startup idempotent | **PASS** | Tables **17 → 17**, factors **24 → 24**; health PASS on second startup |
| Accessible after restart | **PASS** | Second-start health 200, login 200 |

## 4. Application integration summary

Full detail is in `docs/PHASE_6B_APPLICATION_INTEGRATION_REPORT.md`.

| Area | Result |
|---|---|
| Health (first + second startup) | **PASS** (200, database connected) |
| Register / me / logout / login | **PASS** |
| Business creation | **PASS** |
| Manual activity + emission | **PASS** (1000 kWh → **675.0 kg CO₂e**) |
| Document upload / object-key persistence / extraction | **PASS** (extracted 1200 kWh) |
| Owner signed download (exact bytes) | **PASS** |
| Foreign-user download | **PASS** (404) |
| Duplicate upload | **PASS** (409) |
| Unsigned storage access | **PASS** (403) |
| Restart persistence (user/business/activity/document) | **PASS** |
| Storage test-object cleanup | **PASS** (post-DELETE HEAD exists=false) |

Profile note: this verification used the local Supabase test profile (`APP_ENV=development`, `CARBONLENS_REQUIRE_AUTH=true`, cookies not `Secure` over local HTTP). It is not the production HTTPS profile; production must use `APP_ENV=production` with secure cookies.

## 5. Test data retained / cleanup boundary

Synthetic verification created database rows that remain for operator inspection (no DB deletion was authorized/performed):

- users = 2, businesses = 1, activities = 1, documents = 1, emissions = 1 (plus sessions/factors/samples created by normal flows)

The synthetic **Storage object was deleted** and HEAD confirms it no longer exists. Because the application has no document-delete endpoint, the synthetic `documents` metadata row remains and now points to a deleted object; removing synthetic DB rows requires a separate explicit cleanup approval/operation. No existing/customer documents were used or modified.

## 6. Remaining limitations / next actions

1. **Data API/RLS hardening — applied in Phase 6C.** RLS deny-all SQL revoked `anon`/`authenticated`/`PUBLIC` access (see `PHASE_6C_SECURITY_BACKUP_READINESS.md`). Still recommended: disable the Data API master toggle / automatic exposure in the dashboard (CLI readout BLOCKED locally).
2. **Supabase CLI SSL-enforcement readout remains BLOCKED** (`supabase` not on PATH), although the pre-migration `pg_stat_ssl` row now reports TLSv1.3/256-bit. Operator dashboard confirmation is still recommended.
3. **Synthetic DB rows retained** (see §5); storage object cleanup is complete.
4. **Backups:** Free has no automatic backups; take a `pg_dump`/Supabase CLI export before further schema/data changes.
5. **Production profile:** Render must use production env (`APP_ENV=production`, secure cookies, restrictive CORS) — not this local development test profile.

## 7. Stopping condition

Stopped after verification. No commit, push, deploy, additional cloud resources, plan change, SQLite change, or existing-document modification occurred.

**Migration approval boundary honored:** only the approved first additive startup migration + verification ran. The next phase requires separate authorization.
