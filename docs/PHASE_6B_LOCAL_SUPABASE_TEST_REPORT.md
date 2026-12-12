# Phase 6B — Local Supabase Test Report

Status: **local Supabase credentials entered; non-mutating live verification and follow-up TLS/clock rerun completed (see `PHASE_6B_LIVE_SUPABASE_VERIFICATION.md`). Migration not run.** No schema was created and no cloud resource was changed by the verification beyond temporary S3 objects that were deleted.

- Project: `carbonlens`
- Project ref: `oivzhjvdcluugmievjtf`
- Bucket: `documents` (private)
- S3 region: `ap-southeast-1`
- Database access: Session Pooler, port `5432`
- Local branch/HEAD: `main` / `8af3cec` plus uncommitted Phase 6B changes
- Local SQLite database and uploads: **untouched**

No credential value, database URI, access key or signed URL is recorded in
this report or in any tracked file.

---

## 1. Environment file the application actually reads

`backend/config.py` calls:

```python
load_dotenv(BACKEND_DIR / ".env")
```

So the application's default file is **`backend/.env`**. It does not read the
repository root, and it has no built-in multi-environment switch.

Current state:

| Item | State |
|---|---|
| `backend/.env` | **absent** (only `backend/.env.example` exists) |
| Default `DATABASE_URL` | `sqlite:///.../backend/carbonlens.db` |
| Default `STORAGE_BACKEND` | `local` |
| Local SQLite DB/uploads | unchanged by this phase |

Because `backend/.env` is absent, local development still uses SQLite and local
storage exactly as before.

---

## 2. Separate Supabase test environment

A separate file is used instead of replacing the development defaults:

| File | Git state | Purpose |
|---|---|---|
| `backend/.env.supabase` | **ignored** (`.gitignore` rule `backend/.env.supabase`) | Operator-entered local live test values |
| `backend/.env.supabase.example` | not ignored; safe template for commit | Documents the test profile; no secrets |

Loading is explicit through the installed `python-dotenv` CLI:

```powershell
.venv\Scripts\python.exe -m dotenv -f backend\.env.supabase run -- .venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

`python-dotenv` exports the test variables to the child process;
`backend/config.py`'s own `load_dotenv()` does not override already-set
variables. Without this command, the application keeps its SQLite/local
defaults.

Neither `backend/.env` nor the existing SQLite database is created, modified or
migrated by the test profile.

### Configured test values

| Variable | Value |
|---|---|
| `APP_ENV` | `development` (local HTTP test profile) |
| `CARBONLENS_REQUIRE_AUTH` | `true` |
| `CARBONLENS_COOKIE_SECURE` | `false` (local HTTP only) |
| `CARBONLENS_SESSION_TTL_DAYS` | `7` |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` |
| `DATABASE_URL` | Session Pooler URI entered locally (port `5432`) |
| `STORAGE_BACKEND` | `supabase` |
| `SUPABASE_URL` | `https://oivzhjvdcluugmievjtf.storage.supabase.co/storage/v1/s3` |
| `SUPABASE_STORAGE_BUCKET` | `documents` |
| `SUPABASE_S3_REGION` | `ap-southeast-1` |
| `SUPABASE_SIGNED_URL_TTL_SECONDS` | `300` |
| `SUPABASE_S3_ACCESS_KEY` | entered locally |
| `SUPABASE_S3_SECRET_KEY` | entered locally |
| `UPLOAD_DIR` | `.runtime/supabase-test/uploads` (ignored scratch space) |
| `DOCUMENT_PROVIDER` | `local` |
| `DOCUMENT_ALLOW_EXTERNAL` | `false` |

`python -m dotenv` parses all 16 keys. The three sensitive values are present only in the ignored `backend/.env.supabase`; the tracked template contains placeholders only.

---

## 3. Credential entry instructions (operator, local only)

Edit **`backend/.env.supabase`** (not the `.example` file) and replace:

1. **Database URI** — replace the entire `DATABASE_URL` value with the
   **Session Pooler** URI copied from Supabase Dashboard → **Connect**:

   ```text
   postgresql://postgres.oivzhjvdcluugmievjtf:<password>@<session-pooler-host>:5432/postgres
   ```

   - Keep port **5432** (session mode). Do not use the transaction pooler
     (`6543`).
   - Percent-encode reserved characters in the password (`@` → `%40`,
     `:` → `%3A`, `/` → `%2F`, `?` → `%3F`, `#` → `%23`, `&` → `%26`,
     space → `%20`).
   - Do not include angle brackets.

2. **S3 access key ID** — replace `<PASTE_ACCESS_KEY_ID>` with the Access Key
   ID from **Storage → S3**.

3. **S3 secret access key** — replace `<PASTE_SECRET_ACCESS_KEY>` with the
   Secret Access Key from **Storage → S3** (shown once).

Do not paste these values into chat, Git, a report, a screenshot or a Docker
build argument. Save the file locally only.

Confirm no placeholders remain before testing:

```powershell
.venv\Scripts\python.exe -c "from dotenv import dotenv_values; v=dotenv_values('backend/.env.supabase'); print(sorted(k for k,x in v.items() if x and '<' in x))"
```

Expected output after entry: `[]`.

---

## 4. Git exclusion verification

| Check | Result |
|---|---|
| `.gitignore` contains `backend/.env.supabase` | **PASS** |
| `git check-ignore -v backend/.env.supabase` matches line 7 | **PASS** |
| `backend/.env` remains ignored by the existing `.env` rule | **PASS** |
| `backend/.env.supabase` absent from `git status` | **PASS** |
| Template `backend/.env.supabase.example` is not ignored and contains no real values | **PASS** |
| No `.env`, `.db`, SQLite sidecar or credential file is tracked | **PASS** |

The test file is ignored by an exact path rule, so the committed template
remains available while local values stay private.

---

## 5. Safety checks

| Check | Result |
|---|---|
| Default startup still resolves to SQLite | **PASS** |
| Default storage still resolves to `local` | **PASS** |
| Default auth remains off for local development/tests | **PASS** |
| Supabase profile resolves to PostgreSQL + `supabase` storage | **PASS** |
| Fixed storage values match the supplied project/bucket/region | **PASS** |
| Real secrets only in ignored `backend/.env.supabase` | **PASS** |
| Template contains placeholders only | **PASS** |
| `backend/carbonlens.db` opened or migrated | **No** |
| Migration/DDL against Supabase | **None** |
| Existing S3 objects modified/deleted | **None** |

---

## 6. Live verification matrix

Non-mutating live results are recorded in
`docs/PHASE_6B_LIVE_SUPABASE_VERIFICATION.md`. Summary:

| # | Live test | Result | Evidence |
|---|---|---|---|
| 1 | PostgreSQL Session Pooler connectivity | **PASS** | Port 5432; `SELECT 1` succeeded |
| 2 | TLS via `pg_stat_ssl` (final rerun, `sslmode=require`) | **FAIL** | `SELECT 1` PASS and client `pgconn.ssl_in_use()=true`, but `pg_stat_ssl` still `ssl=false` with null version/cipher/bits; prior `sslmode=disable` probe was accepted. Supabase CLI enforcement readout is **BLOCKED** (`supabase` not on PATH). |
| 3 | Identity/permissions, no DDL | **PASS** | PostgreSQL 17.12, UTC, required privileges, `public` tables = 0 |
| 4 | S3 endpoint connectivity | **PASS** | Signed PUT/HEAD/GET succeeded |
| 5 | Temporary object cleanup | **PASS** | DELETE then HEAD exists=false |
| 6 | Unsigned/private denial | **PASS** | Unsigned GET 403; public URL form 400 |
| 7 | Signed URL regression (clock rerun) | **PASS** | Offset within 5s (`+0.1s` first probe; `-0.8s` in regression). Fresh 300s URL HTTP 200 with exact 45-byte content; 1s URL rejected after 4s (`ExpiredToken`); temporary object deleted (HEAD exists=false). Windows Time now syncing via `time.windows.com`. |

Final investigation detail: Supabase CLI exact command **BLOCKED** (`CommandNotFoundException`, not on PATH); project SSL-enforcement setting **BLOCKED** (not guessed); dashboard path is Database → Settings → Enforce SSL on incoming connections. Fresh require connection **PASS**; `SELECT 1` **PASS**; client→pooler TLS **PASS**; pooler→PostgreSQL `pg_stat_ssl` **FAIL**; version/cipher/bits **BLOCKED** (null/not exposed). Windows Time: initially stopped/disabled (`Type=NoSync`, no `NtpServer`) with offset `+216.2s`/`+215.6s`; after operator synchronization, `w32tm /query /status` reports NTP sync via `time.windows.com` and the measured offset is within 5s (`+0.1s` first probe, `-0.8s` in the gated regression). The gated signed-URL regression then passed (300s exact content, 1s expiry, cleanup).

Migration-dependent checks (schema creation, advisory lock startup, app persistence/restart, API upload/extraction/foreign-user via database) remain **not run** because migration approval was not given. They are BLOCKED only by that approval gate, not by credentials or connectivity.

### Planned commands (after approval)

```powershell
# Backend with the Supabase test profile
.venv\Scripts\python.exe -m dotenv -f backend\.env.supabase run -- .venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

# Health
curl.exe -sS http://127.0.0.1:8000/api/health
```

All database/storage assertions will be run by a read-only verification script
plus one approved startup; no `DROP`, `TRUNCATE`, bulk import or destructive
migration will be executed. Synthetic PDFs only.

---

## 7. Approval gate

Credentials are entered locally. Migration has **not** been approved or run.

Explicit migration approval is requested only after these unresolved findings: Supabase CLI enforcement readout is BLOCKED (`supabase` not on PATH), `pg_stat_ssl` remains `ssl=false`, and the prior `sslmode=disable` probe was accepted. The Windows clock finding is now resolved (NTP sync via `time.windows.com`; measured offset within 5s) and the gated signed-URL regression passed. No migration was run and the Supabase `public` schema remains empty. Operator next action: enable/confirm Database → Settings → Enforce SSL on incoming connections, then explicitly approve migration if proceeding. The application's local SQLite environment is unaffected and remains the default.
