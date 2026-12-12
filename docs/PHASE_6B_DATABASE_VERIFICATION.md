# Phase 6B — Database Verification

Status: **verified against an isolated local PostgreSQL 18.4 cluster, plus the approved live Supabase first migration (see §8).** The local SQLite database was not modified or migrated.

The live Supabase connection (session pooler/direct endpoint, TLS handshake,
roles, latency and connection accounting) remains an operator check after the
project and credentials exist.

---

## 1. Implementation inspected

| File | Relevant behavior |
|---|---|
| `backend/database.py` | Normalizes bare `postgresql://` to `postgresql+psycopg`; SQLite keeps `check_same_thread=False`; PostgreSQL uses pool size 5, overflow 2, pre-ping, recycle 300 s, and `sslmode=require` for non-local hosts. |
| `backend/migrations.py` | Additive `create_all`, missing-column `ALTER TABLE ADD COLUMN`, SQLite-only table rebuild guard, and a PostgreSQL advisory lock for startup. |
| `backend/main.py` | Startup validates production config, then runs schema + factor seeding under the advisory lock; `/api/health` runs `SELECT 1`. |
| `backend/models/database_models.py` | Integer PKs, strings, floats, booleans, JSON, text, timestamps, unique constraints and foreign keys. |
| `backend/security.py` | Hashed opaque session tokens, PBKDF2 passwords, session expiry resolution, uniform 404 ownership checks. |
| `backend/routes/auth.py` | Register/login/logout/me/claim; HttpOnly session cookie. |
| `backend/requirements.txt` | `psycopg[binary]>=3.1,<4`; SQLite remains the default. |
| `backend/.env.example` | Exact `DATABASE_URL`, `SUPABASE_*` and production auth variables. |

---

## 2. Test environment

- PostgreSQL **18.4** binaries at `C:\Program Files\PostgreSQL\18\bin`.
- Throwaway cluster created with `initdb --auth=trust`, started on a free
  loopback port, and stopped after each test.
- Throwaway databases: `carbonlens_test`, `carbonlens_concurrent`,
  `carbonlens_app`, `ts_test`.
- No external service contacted.
- The application's normal test suite uses SQLite; the PostgreSQL path was
  exercised separately with the real `psycopg` driver.

---

## 3. Results

### 3.1 Driver, dialect and TLS

| Check | Result |
|---|---|
| Bare `postgresql://user:pw@host/db` normalized to `postgresql+psycopg://...` | **PASS** |
| SQLite URL passes through unchanged | **PASS** |
| PostgreSQL engine uses `pool_pre_ping=True` | **PASS** |
| Pool size 5 with max overflow 2 | **PASS** |
| `pool_recycle=300` | **PASS** |
| Remote host receives `connect_args={"sslmode": "require"}` | **PASS** |
| Localhost does not force TLS (test cluster is plaintext) | **PASS** |
| Live Supabase TLS handshake | **Pending credentials** |

`sslmode=require` encrypts the connection but does not verify the server
certificate. Optional `verify-full` needs the Supabase root certificate in the
runtime image; it is not bundled today.

### 3.2 Schema, types and constraints

`ensure_schema` created **17 tables** on a fresh PostgreSQL database:

```text
activities, auth_sessions, businesses, calculation_history,
document_line_items, documents, emission_factors, emissions,
equipment, example_workspaces, finance_assessments, implementations,
investment_plans, passports, production, recommendations, users
```

Representative PostgreSQL types:

| Column | PostgreSQL type |
|---|---|
| `users.id` | `INTEGER` (serial PK) |
| `users.email` | `VARCHAR(320)` unique |
| `documents.raw_extraction` / `confirmed_values` / `extraction_warnings` | `JSON` |
| `emissions.kg_co2e` | `DOUBLE PRECISION` |
| `emissions.scope` | `INTEGER` |
| `activities.confirmed` | `BOOLEAN` |
| `emission_factors.source_document` | `TEXT` |
| `auth_sessions.expires_at` | `TIMESTAMP WITHOUT TIME ZONE` |

Constraints verified:

- `users.email` unique.
- `documents (business_id, sha256)` unique (duplicate-file protection).
- `auth_sessions.token_hash` unique (one session row per token hash).
- Foreign keys:
  - `businesses.owner_user_id → users.id`
  - `documents.business_id → businesses.id`
  - `activities.business_id → businesses.id`
  - `activities.document_id → documents.id`
  - `emissions.activity_id → activities.id`
  - `emissions.factor_id → emission_factors.id`
  - `auth_sessions.user_id → users.id`

### 3.3 Data and deterministic emissions

| Check | Result |
|---|---|
| Factor seeding is idempotent | **PASS** |
| User + business + activity insert | **PASS** |
| 1000 kWh grid electricity emission | **675.0 kg CO₂** |
| Store and retrieve emission | **PASS** |

The deterministic CEA factor path is unchanged by Phase 6B.

### 3.4 Authentication and sessions

| Check | Result |
|---|---|
| Session token stored as a 64-character SHA-256 hash, not plaintext | **PASS** |
| Session resolves to the correct user | **PASS** |
| Expiry timestamp present | **PASS** |
| Expiry TTL equals 7 days (604800 s) independent of DB timezone | **PASS after fix** |
| Duplicate token hash rejected by unique constraint | **PASS** |
| Production cookie is `HttpOnly`, `Secure`, `SameSite=lax` | **PASS** |

The session TTL check does not depend on the Supabase server timezone; see
the defect below.

### 3.5 Foreign-key integrity and health

| Check | Result |
|---|---|
| Inserting a document with a non-existent `business_id` | **Blocked with `IntegrityError`** |
| `SELECT 1` health query | **PASS** |
| `/api/health` against PostgreSQL | `200`, `database="connected"`, `environment="production"`, `auth_required=true` |
| Production headers | HSTS and CSP present |

### 3.6 Concurrent startup safety

This was a real defect found during Phase 6B.

**Before the fix:** two threads/processes calling `ensure_schema` on a fresh
database both passed the check-then-create step. One succeeded; the other
failed with:

```text
IntegrityError: duplicate key value violates unique constraint
"pg_type_typname_nsp_index"
DETAIL: Key (typname, typnamespace)=(users, 2200) already exists.
[SQL: CREATE TABLE users (...)]
```

**Fix:** `backend/migrations.py` now provides `startup_lock(engine)`, a
PostgreSQL session-level advisory lock (`pg_advisory_lock`), and
`backend/main.py` wraps schema creation **and** factor seeding in it. SQLite
remains a no-lock single-process default.

**After the fix:** two simultaneous workers both succeeded. One created all 17
tables; the other observed the completed schema and performed no work. The
regression is covered by `tests/test_phase5g_prep.py`.

The lock is released automatically if the process dies, so a crashed container
cannot leave the database permanently locked.

### 3.7 Production-mode application flow against PostgreSQL

A production-mode app (`APP_ENV=production`, auth required, secure cookies) was
run against a throwaway PostgreSQL database:

| Flow | Result |
|---|---|
| Startup + `/api/health` | **200**, database connected |
| Register two users | **201** each |
| Business creation | **201** |
| Manual 1000 kWh activity | **201**, emission **675.0 kg** |
| Synthetic PDF upload | **201** |
| Local stored reference is an absolute path (local backend) | **PASS** |
| Extraction | **200**, **1200 kWh** |
| Owner document download | **200**, 1507 bytes |
| Foreign user document download | **404** |
| Duplicate PDF upload | **409** |
| Restart against the same database + login | **200** |
| Business persisted after restart | **1** |
| Document persisted after restart | **1** |
| Tables after restart | **17** |

The remote-storage variant (object key instead of a local path) is covered in
`docs/PHASE_6B_STORAGE_VERIFICATION.md`.

---

## 4. Defects found and fixed

### 4.1 Concurrent startup migration race

- **Symptom:** duplicate type/table error when two instances start together.
- **Impact:** a rolling deploy or two replicas could leave one instance failed.
- **Fix:** `startup_lock` advisory lock around `ensure_schema` + `seed_factors`.
- **Verification:** two concurrent workers both succeed; one performs the DDL,
  the other no-ops.

### 4.2 Session expiry shifted by the database timezone

- **Symptom:** an aware UTC expiry written to a `TIMESTAMP WITHOUT TIME ZONE`
  column was converted to the database session timezone before the offset was
  dropped. On a test cluster set to `Asia/Calcutta`, the stored TTL was
  7 days + 5 h 30 m.
- **Impact:** session lifetime was longer (or could be shorter on a
  UTC-negative database timezone), weakening the configured TTL.
- **Fix:** `backend/security.py` stores naive UTC (`_utc_naive()`) and treats
  naive values as UTC on read.
- **Verification:** remaining TTL measured at **604800 s** after the fix.

---

## 5. Migration safety

- No destructive migration exists for PostgreSQL.
- A fresh database is created with `Base.metadata.create_all`.
- Existing PostgreSQL tables only receive missing columns through additive
  `ALTER TABLE ... ADD COLUMN`.
- The SQLite table-rebuild path is explicitly skipped on non-SQLite dialects.
- The local SQLite database (`backend/carbonlens.db`) was not opened for
  migration, modified or copied.
- No existing Supabase project was contacted or changed.
- Startup is serialized by the advisory lock, so simultaneous starts cannot
  race.
- Factor seeding is idempotent and runs inside the same lock.

---

## 6. Remaining live-only checks (after credentials)

These cannot be proven without the operator-created project:

1. Connect through the actual Supabase **session pooler** URL and confirm the
   TLS handshake and `sslmode=require` behavior.
2. Confirm the pooler accepts the application's prepared statements and the
   advisory lock.
3. Confirm the Supabase database role is the table owner and that the
   application's direct connection is unaffected by the Data API/RLS
   hardening.
4. Confirm the project timezone (Supabase defaults to UTC) and that session
   expiry still measures 7 days.
5. Confirm the connection count stays below the Free limits while the app is
   idle and under a small demo load.
6. Run a `pg_dump`/Supabase CLI export and a restore into a scratch database.
7. Confirm the Free plan's 500 MB database size is sufficient for the demo and
   monitor usage in the dashboard.

---

## 7. Commands used

```powershell
# Full backend suite (includes PostgreSQL regression when binaries exist)
.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider
# Result: 123 passed

# Full workflow (backend + real browser workflows)
cmd /c run-tests.cmd
# Result: 144 PASS / 0 FAIL / 0 BLOCKED
```

The isolated PostgreSQL harness used `initdb`, `pg_ctl`, `psycopg` and the real
`ensure_schema`/`startup_lock`/`security` code. It was run from a temporary
directory and does not form part of the committed application state.

---

## 8. Live Supabase first-migration addendum (approved)

The operator explicitly approved the first additive migration. Prechecks confirmed the Session Pooler target (port 5432, `sslmode=require`), PostgreSQL dialect (not SQLite), and **0** pre-existing `public` tables. The existing lifespan startup (`startup_lock` → `ensure_schema` + `seed_factors`) was then executed once; see `docs/PHASE_6B_MIGRATION_REPORT.md`.

| Live check | Result | Evidence |
|---|---|---|
| Tables created | **PASS** | 17 application tables in `public` |
| Indexes/constraints | **PASS** | `pg_indexes`=24 (17 PK + 7 unique); PK=17, unique=7, FK=19 |
| Seed data | **PASS** | `emission_factors`=24 before and after second startup |
| Integrity/timezone | **PASS** | Orphans=0; timezone `UTC`; `SELECT 1` PASS |
| Session expiry | **PASS** | Naive-UTC expiry, remaining ≈604799s (7 days) |
| Advisory lock | **PASS** | Held lock blocks `pg_try_advisory_lock`; released lock admits it |
| Second startup idempotent | **PASS** | Tables/factors unchanged; health/login PASS |
| Live TLS at precheck | **PASS** | `pg_stat_ssl`: `ssl=true`, TLSv1.3, cipher present, 256 bits (CLI settings readout remains BLOCKED; see live report) |

Synthetic verification rows remain in the database (users=2, businesses=1, activities=1, documents=1, emissions=1); the synthetic Storage object was deleted. Data API/RLS hardening and backups remain separate next actions; §6 items 1–4 are now evidenced live, items 5–7 remain operator follow-ups.
