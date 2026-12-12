# Phase 5G Database & Storage Plan — PostgreSQL + Supabase Object Storage

Preparation only: no external database was contacted, no migration ran against
a real Supabase project, and no existing documents were uploaded anywhere.
Local SQLite development is fully preserved.

## 1. PostgreSQL compatibility

### What was inspected

All SQLAlchemy access goes through `backend/database.py` (`create_engine` +
sessionmaker) and ORM queries in routes/engines. SQLite-specific surface found:

| Location | SQLite specificity | PostgreSQL handling |
|---|---|---|
| `backend/database.py` | `check_same_thread` connect arg | Dialect branch: SQLite unchanged; PostgreSQL gets `pool_pre_ping`, bounded pool (5+2), recycle, and `sslmode=require` for non-local hosts |
| `backend/migrations.py` | `PRAGMA foreign_keys`, `PRAGMA table_info` in table rebuild | Rebuild path now raises/skips on non-SQLite (logged); fresh PostgreSQL schemas are created by `create_all`; additive `ADD COLUMN` works on both |
| Engine creation | Bare `postgresql://` URLs (Supabase style) | Normalized to `postgresql+psycopg://` via SQLAlchemy URL API |
| Models | `JSON`, `Float`, `Boolean`, string PK/FK patterns | Portable; enums avoided; no SQLite-only types |
| Queries | `func.upper`, `func.count/sum/coalesce` | Portable SQLAlchemy functions |

### What changed

- `backend/database.py`: `normalize_database_url()` + `engine_kwargs()` +
  `build_engine()` (pure, unit-tested), engine built from the active
  `DATABASE_URL` exactly as before for SQLite.
- `backend/migrations.py`: dialect guard around the SQLite table-rebuild
  path (skip + warn on PostgreSQL instead of emitting PRAGMAs).
- `backend/requirements.txt`: `psycopg[binary]>=3.1,<4` added (only imported
  by SQLAlchemy when a PostgreSQL URL is selected).

### Supabase connection guidance (for the eventual provisioning step)

- Use the **pooled transaction connection string** (port 6543) for the app;
  run migrations/seed scripts against the **direct/session connection**
  (port 5432). `pool_pre_ping` + recycle tolerate pooler churn.
- TLS: URLs without `sslmode` get `sslmode=require` automatically for
  non-local hosts in `engine_kwargs`.
- Ownership/transactions: unchanged — SQLAlchemy sessions, same models,
  `owner_user_id` checks in handlers. Calculation engines are DB-agnostic
  pure functions over records; outputs are identical (verified: the isolated
  PostgreSQL test recomputes the same 675 kg CO2 for the canonical fixture).

### Verification performed here

- Adapter unit tests: URL normalization, pool/TLS argument classification.
- Isolated **local PostgreSQL 18 cluster** test (throwaway datadir on a free
  port, via the installed server binaries): `ensure_schema` on an empty
  database, seed factors, owner-scoped business/activity insert, and a
  stored carbon calculation returning the identical 675 kg — then the
  cluster is stopped and deleted. Skipped cleanly where no PostgreSQL
  binaries exist. (See final test counts in the Phase 5G report summary.)
- SQLite suite unchanged: all pre-existing tests still run on SQLite.

## 2. Object storage abstraction

### Design (`backend/storage.py`)

- `LocalStorage` — existing filesystem behaviour under `UPLOAD_DIR`
  (absolute paths stored in `documents.stored_path`, as before).
- `SupabaseStorage` — private bucket via Supabase's S3-compatible SigV4 API
  (stdlib HMAC signing; verified against the AWS known-answer vector).
  The database stores only the object **key**
  (`<business_id>/<uuid>_<safe_name>`); the S3 secret key is server-only.
- Dispatch is by stored-reference shape: absolute path → local file;
  relative key → Supabase object. Legacy local rows therefore keep working
  in either mode; new uploads follow `STORAGE_BACKEND`.

### Flows (unchanged guarantees)

- **Upload**: same extension/MIME/signature validation and 10 MB cap
  (`document_engine.validate_upload`); duplicate-SHA check runs **before**
  the remote write (no orphan objects); the container never needs the
  uploads directory to persist business documents.
- **Extraction**: objects are materialized to a temp file under
  `UPLOAD_DIR/.tmp` only for the duration of OCR/rules processing, then
  deleted — the extraction pipeline’s filesystem interface is unchanged.
- **Download/preview**: ownership is asserted in the handler first; local
  files stream via `FileResponse`; remote objects redirect to a short-lived
  signed URL (default 300s, env-tunable) minted only after the ownership
  check. Foreign users get 404 and no URL is minted (tested).
- **Missing objects**: extraction returns the existing 410; download returns
  the existing 404 “Original file is unavailable” semantics via failed
  signing/fetch paths — never a fabricated file.
- **PDF generation**: passports are DB rows rendered on demand; PDFs were
  never stored as files, so storage migration does not affect them.

### Configuration

`STORAGE_BACKEND=supabase` plus `SUPABASE_URL`, `SUPABASE_S3_ACCESS_KEY`,
`SUPABASE_S3_SECRET_KEY`, `SUPABASE_STORAGE_BUCKET` (default `documents`,
must exist privately), `SUPABASE_S3_REGION` (verify against the provisioned
project at go-live), `SUPABASE_SIGNED_URL_TTL_SECONDS`. Startup validation in
production fails if the Supabase backend is selected without credentials.

### Tests

Local round-trip; AWS SigV4 known-answer vector; MockTransport round-trip
asserting signed Authorization headers and that the secret never appears in
URLs; full route-level remote flow (upload → extract 1200 kWh → owner 302
signed redirect → stranger 404 with zero signed-URL mints).

## 3. Demo-data strategy

- Separate demo account only (`tools/seed_demo_user.py`, operator-invoked,
  password via env, idempotent, `is_demo` flagged; creates one owned
  `DEMO …` business). It is never auto-seeded by the app or migrations.
- Sample documents are the generated, watermarked TEST/DEMO fixtures
  (example endpoints / `tools/make_test_documents.py`) — reproducible and
  free of real business data.
- Legacy unowned businesses remain invisible in auth mode until claimed with
  the operator claim code; demo records cannot leak between accounts
  (ownership checks apply identically).

## 4. Rollback

- Database: point `DATABASE_URL` back to the pre-migration SQLite file
  (untouched by this phase) — the schema additions are inert for old code.
- Storage: set `STORAGE_BACKEND=local`; rows written remotely use relative
  keys and would need their objects downloaded back (documented operator
  step) before switching readers — do not flip modes mid-flight blindly.
