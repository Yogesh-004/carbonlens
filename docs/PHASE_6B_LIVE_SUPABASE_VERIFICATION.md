# Phase 6B — Live Supabase Verification (non-mutating)

Status: **initial run FAIL; follow-up and final investigations still have TLS/clock findings — see Resolution rerun / Final investigation below.** PostgreSQL and S3 are reachable and functional, but:

1. `pg_stat_ssl` reports `ssl=false` for the PostgreSQL backend leg.
2. A presigned URL generated with the workstation clock was rejected as expired in the initial 60-second test because the workstation clock was about 214 seconds behind Supabase. In the follow-up rerun, a fresh 300-second URL succeeded, but the measured offset remained about 215.5 seconds.

No migration or DDL was run. No application tables were created. Storage changes were limited to one uniquely named temporary synthetic object, which was deleted. No existing object or bucket policy was modified. Nothing was committed, pushed, or deployed.

- Project: `carbonlens`
- Project ref: `oivzhjvdcluugmievjtf`
- Bucket: `documents` (private)
- S3 region: `ap-southeast-1`
- Database: Session Pooler, port `5432`
- Test env file: `backend/.env.supabase` (Git-ignored; real values present locally)
- Template: `backend/.env.supabase.example` (placeholders only)

No passwords, connection-string passwords, S3 keys, signed URLs, signatures, or other secret values are included below.

---

## Resolution rerun — Enforce SSL and clock-sync follow-up

The operator was asked to enable **Database → Settings → Enforce SSL on incoming connections** and synchronize the Windows clock before this rerun. The rerun below records what was actually measured; it does not assume those operator actions took effect.

| Step | Result | Sanitized evidence |
|---|---|---|
| Workstation clock sync precondition | **FAIL** | Supabase server time minus workstation time measured `+215.5s` from the storage `Date` header |
| 1. Reconnect with Session Pooler port 5432 and `sslmode=require` | **PASS** | Connected successfully |
| 2. `SELECT 1` | **PASS** | Returned `1` |
| 3. `pg_stat_ssl` pooler-to-Postgres leg reports SSL | **FAIL** | `ssl=false`, `version=null`, `cipher=null`, `bits=null` |
| 4. Client-to-pooler leg uses TLS | **PASS** | `pgconn.ssl_in_use()=true` under `sslmode=require` |
| 5. Record TLS version/cipher where available | **BLOCKED** | Not exposed: `pg_stat_ssl` fields were null and psycopg exposed only the boolean TLS-in-use flag |
| 5a. Enforce-SSL probe (`sslmode=disable` must be rejected) | **FAIL** | Plaintext-mode connection was accepted |
| 6. Fresh 300-second signed URL with local clock | **PASS** | HTTP 200, `X-Amz-Expires=300`, signature present, secret absent, no public path |
| 7. Immediate download / exact content | **PASS** | Returned the exact 39-byte synthetic payload |
| 8. Expiry after configured lifetime (short-lived URL) | **PASS** | 1-second URL rejected after 4 seconds with HTTP 400 `ExpiredToken` |
| 9. Temporary object deleted | **PASS** | Post-DELETE signed HEAD returned exists=false |

Interpretation: client-to-pooler TLS works when required, and the fresh 300-second signed URL works despite the remaining clock skew because the TTL exceeds the offset. However, as measured in this rerun, Enforce SSL is not yet effective through the Session Pooler (`pg_stat_ssl` still false and `sslmode=disable` still accepted), and the workstation clock is still offset by about 215.5 seconds. No DDL or migration was run; `public` table count remained `0`.

## Final investigation — SSL enforcement CLI, Windows clock, gated signed-URL regression

| Check | Result | Sanitized evidence |
|---|---|---|
| Supabase CLI availability | **BLOCKED** | Exact command `supabase ssl-enforcement get --project-ref oivzhjvdcluugmievjtf --experimental` returned `CommandNotFoundException` (`supabase` is not recognized / not on PATH); `where.exe supabase` found no binary. No CLI was installed or downloaded in this pass. |
| Project-level SSL enforcement setting | **BLOCKED** | Cannot be verified without the CLI or operator dashboard confirmation; not guessed. Prior `sslmode=disable` acceptance is effectiveness evidence, not a settings readout. |
| Fresh Session Pooler connection (`sslmode=require`) | **PASS** | Connected on port 5432; `SELECT 1` returned `1`; `public` tables remained `0` |
| Client → pooler TLS | **PASS** | `pgconn.ssl_in_use() == true` under `sslmode=require` |
| Pooler → PostgreSQL TLS (`pg_stat_ssl`) | **FAIL** | `ssl=false`; version/cipher/bits null, so backend-leg encryption is **not** established by this evidence |
| TLS version/cipher/bits | **BLOCKED** | Not exposed by `pg_stat_ssl` (null); psycopg exposed only the boolean client TLS-in-use flag |
| Enforce-SSL effectiveness | **FAIL** | Prior rerun accepted `sslmode=disable`; a fresh disable probe was not rerun in this final pass because enforcement confirmation was unavailable. Do not `disable` in `DATABASE_URL`; the app path requires TLS. |
| Windows Time status (`w32tm /query /status`) | **BLOCKED** | `The service has not been started. (0x80070426)`; `/source` and `/peers` returned the same error |
| One-time sync attempt (`net start w32time`; `w32tm /resync`; `w32tm /query /status`) | **FAIL** | Agent shell is not elevated: `net start w32time` returned `System error 5 / Access is denied`; resync/query still reported service not started. Not retried/forced. |
| Service/source investigation | **FAIL** | `sc query w32time`: `STOPPED`; `sc qc`/service: `START_TYPE 4 DISABLED`, `Stopped/Disabled`; registry `W32Time\Parameters Type=NoSync`; `NtpClient\NtpServer` value not found (`Enabled=1`, `SpecialPollInterval=0x8000` present) |
| Clock offset before sync | **FAIL** | Supabase storage `Date` minus workstation midpoint: `+216.2s` (unsigned probe returned 403) |
| Clock offset after sync attempt | **FAIL** | Re-measured `+215.6s`; target is within 5 seconds |
| Signed-URL regression (300s + expiry + cleanup) | **BLOCKED** | Not rerun in this final pass because the ≤5s clock precondition is not met. Prior rerun evidence remains: fresh 300s URL HTTP 200 with exact content, 1s URL expired, temp object deleted. |

Why `sslmode=disable` can be accepted while client TLS also works: with `require`/`prefer`, the client negotiates TLS to the pooler (`ssl_in_use=true`). Acceptance of `disable` separately proves the pooler still permitted a plaintext-mode attempt at measurement time, so enforcement was not effective for that path then. `pg_stat_ssl=false` does not by itself prove the client leg was plaintext; it reports the backend row visible through the pooler and no version/cipher/bits were available to establish pooler→PostgreSQL encryption.

Operator action if the dashboard setting is off: Supabase Dashboard → project → **Database → Settings → Enforce SSL on incoming connections**, enable it for project `oivzhjvdcluugmievjtf`, then confirm/retry. Do not enable from here without explicit operator approval.

Operator clock action (elevated Command Prompt): because the service is `Disabled` and configured `Type=NoSync` with no `NtpServer` value, `net start w32time` + `w32tm /resync` alone may not sync. First set startup to Manual and configure an NTP source (for example `time.windows.com`), then run `net start w32time`, `w32tm /resync`, and `w32tm /query /status`. Re-measure until the offset is within 5 seconds before rerunning the signed-URL regression.

### Clock verification rerun — synchronization succeeded

After the operator synchronized Windows Time, `w32tm /query /status` reported a secondary NTP reference (`time.windows.com`), stratum 5, with a successful sync recorded. Measured Supabase-minus-workstation offset was `+0.1s` on the first probe and `-0.8s` inside the gated regression (HTTP `Date` has 1-second resolution), i.e. within the 5-second target.

| Check | Result | Evidence |
|---|---|---|
| Clock offset vs Supabase Storage `Date` | **PASS** | `-0.8s` in regression probe (first probe `+0.1s`); unsigned probe HTTP 403 |
| Fresh 300-second signed URL | **PASS** | HTTP 200, `X-Amz-Expires=300`, signature present, secret absent, no public path |
| Exact content | **PASS** | Returned the exact 45-byte synthetic payload |
| Short-lived expiry | **PASS** | 1-second URL rejected after 4 seconds, HTTP 400 `ExpiredToken` |
| Temporary object cleanup | **PASS** | Only the created test object was deleted; post-DELETE HEAD exists=false |

---

## 1. PostgreSQL Session Pooler connectivity

**Result: PASS**

Sanitized evidence:

- Connected through the Session Pooler on port `5432`.
- Database: `postgres`
- `SELECT 1`: PASS
- Application engine configuration injects `sslmode=require` for non-local PostgreSQL hosts when the URL does not specify an SSL mode.

The entered URL was checked for local-file safety only; its password is not reproduced here.

## 2. TLS via `pg_stat_ssl`

**Result: FAIL**

`pg_stat_ssl` was queried for the current backend (`pid = pg_backend_pid()`), for each explicit client SSL mode:

| Client `sslmode` | Connected | Client `pgconn.ssl_in_use()` | `pg_stat_ssl.ssl` | `pg_stat_ssl.version` | Cipher present | Bits |
|---|---:|---:|---:|---|---:|---:|
| `require` | Yes | `true` | `false` | null | No | null |
| `prefer` | Yes | `true` | `false` | null | No | null |
| `disable` | Yes | `false` | `false` | null | No | null |

Interpretation:

- The **client-to-pooler leg is using TLS** when the client requests/requires it (`pgconn.ssl_in_use() == true` for `require` and `prefer`).
- The requested `pg_stat_ssl` criterion nevertheless **fails**: the backend row visible through the Session Pooler reports `ssl=false` with no version, cipher, or bits. That row describes the pooler-to-PostgreSQL backend leg rather than proving the client leg.
- The pooler also accepted an explicit `sslmode=disable` connection. CarbonLens's PostgreSQL engine adds `sslmode=require` for remote hosts unless the URL already specifies a mode, so the application path requires TLS; do not set `sslmode=disable` in `DATABASE_URL`.

## 3. Database identity and permissions

**Result: PASS**

Sanitized evidence:

- Current database: `postgres`
- Current user: `postgres`
- Server port: `5432`
- Server version: `17.12`
- Timezone: `UTC`
- Active sessions for this database during the check: `8`
- `rolsuper=false`
- `rolcreatedb=true`
- `rolcreaterole=true`
- Database `CONNECT`: `true`
- Schema `public` `USAGE`: `true`
- Schema `public` `CREATE`: `true`
- Existing tables in schema `public`: `0`

Only `SELECT` statements were used for identity, role, privilege, session, and table-count checks. No tables were created or altered.

## 4. Supabase S3 endpoint connectivity

**Result: PASS**

The configured S3 endpoint/region signed requests successfully against the private `documents` bucket. Evidence is the PUT/HEAD/GET sequence in section 5; no endpoint credentials are reproduced.

## 5. Temporary object PUT, HEAD, GET, and DELETE

**Result: PASS**

A uniquely named synthetic PDF object was used under a `phase6b-selftest/` prefix:

| Operation | Result | Sanitized evidence |
|---|---|---|
| HEAD before PUT | PASS | Object did not exist |
| PUT | PASS | Created only the temporary test object |
| HEAD after PUT | PASS | Signed HEAD returned exists=true |
| GET | PASS | Returned 46 bytes; byte-for-byte match with the synthetic payload |
| DELETE | PASS | Signed DELETE completed |
| HEAD after DELETE | PASS | Signed HEAD returned exists=false |
| Cleanup | PASS | Temporary object removed; no other object was touched |

## 6. Unsigned/private access denial

**Result: PASS**

- Unsigned S3 GET for the temporary object: **403**
- Public-object URL form (`/storage/v1/object/public/...`): **400**, not 200

This confirms the temporary object was not publicly readable. Bucket policies were not changed.

## 7. Signed URL generation and expiry

**Result: FAIL on the workstation clock; PASS after measuring Supabase server time**

| Check | Result | Sanitized evidence |
|---|---|---|
| Presigned URL using workstation clock, 60-second expiry | FAIL | HTTP 400, `ExpiredToken`; measured Supabase-minus-workstation offset about `+214.2s` |
| Presigned URL using measured server time, 60-second expiry | PASS | HTTP 200; returned the same 46 bytes |
| Signed URL parameters | PASS | `AWS4-HMAC-SHA256`, `X-Amz-Expires=60`, signature present, secret absent, no `/object/public/` path |
| Expiry enforcement | PASS | A 1-second URL was rejected with HTTP 400 `ExpiredToken` after 5 seconds |

The signature algorithm, region, bucket, and credentials are therefore valid. The failure is a workstation clock-skew issue: sync the local Windows clock/NTP before relying on short-lived signed URLs locally. The default 300-second TTL has more tolerance, but a roughly 214-second skew still reduces the effective window.

---

## Summary matrix

| # | Requested verification | Result |
|---|---|---|
| 1 | Session Pooler connectivity on port 5432 | **PASS** |
| 2 | TLS using `pg_stat_ssl` | **FAIL** |
| 3 | Database identity and permissions | **PASS** |
| 4 | S3 endpoint connectivity | **PASS** |
| 5 | PUT/HEAD/GET/DELETE with temporary object | **PASS** |
| 6 | Unsigned/private access denied | **PASS** |
| 7 | Signed URL generation and expiry | **FAIL** using workstation clock; **PASS** with measured server clock |

Internal granular checks: **13 PASS, 2 FAIL, 0 BLOCKED** in the primary run, plus the explicit TLS-mode diagnostic above.

## Safety confirmation (pre-migration runs)

- Migrations/DDL: **none in the pre-migration runs** (the later approved first migration is reported in `PHASE_6B_MIGRATION_REPORT.md`)
- Application tables created in pre-migration runs: **none** (`public` table count remained `0` at query time)
- Existing objects modified/deleted: **none**
- Bucket policies changed: **none**
- Temporary test object cleanup: **PASS**
- Local SQLite database modified: **no**
- Commit/push/deploy: **none**

## Approved first migration (executed)

Prechecks passed (Session Pooler 5432, `sslmode=require`, PostgreSQL not SQLite, `public` tables = 0). The existing lifespan startup migration was then approved and executed once; full evidence is in `docs/PHASE_6B_MIGRATION_REPORT.md` and `docs/PHASE_6B_APPLICATION_INTEGRATION_REPORT.md`.

| Migration/integration area | Result |
|---|---|
| Schema creation (17 tables, 24 indexes, 19 FKs) | **PASS** |
| Factor seeding + second-startup idempotence | **PASS** (24 factors, unchanged) |
| Advisory lock / restart persistence | **PASS** |
| App auth/business/activity/emission (675.0 kg) | **PASS** |
| Document upload/extract/signed download/foreign 404/duplicate 409 | **PASS** |
| Storage test-object cleanup | **PASS** |

At pre-migration, `pg_stat_ssl` reported `ssl=true`, TLSv1.3, cipher present, 256 bits for the `sslmode=require` connection. The Supabase CLI settings readout remains **BLOCKED** (CLI not on PATH), and Data API/RLS hardening was not part of this migration.

## Follow-up before migration approval

1. Confirm Enforce SSL in Database → Settings; CLI readout remains **BLOCKED** (`supabase` not on PATH). Pre-migration `pg_stat_ssl` now reports `ssl=true` (TLSv1.3, 256 bits), but Data API/RLS hardening after table creation is still pending and was not part of the approved migration.
2. Windows clock is now synchronized: `w32tm /query /status` reports NTP sync via `time.windows.com`, and the measured Supabase-minus-workstation offset is within 5 seconds (`+0.1s` first probe, `-0.8s` in the gated regression). The rerun fresh 300-second signed URL returned the exact payload, the 1-second URL expired, and the temporary object was deleted.
3. Keep `backend/.env.supabase` local and ignored; keep only placeholders in `backend/.env.supabase.example`.
4. The approved first migration has now been executed and verified (see above and `PHASE_6B_MIGRATION_REPORT.md`). No further migration/deploy is authorized by that approval; synthetic verification DB rows remain (Storage object deleted) pending a separate cleanup decision.
