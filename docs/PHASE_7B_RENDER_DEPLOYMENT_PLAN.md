# Phase 7B — Render Deployment Plan & Configuration Audit

Status: **READY TO DEPLOY pending operator actions in §10.** Preparation/audit only — no Render service was created, nothing was deployed/exposed, no Supabase schema/data was changed, no synthetic records were deleted, and no Git commit/push or Docker publish was performed in this phase.

Classifications used: **PASS** / **FAIL** / **BLOCKED** / **NEEDS OPERATOR ACTION**.

---

## 1. Final architecture

```text
Browser (HTTPS)
  └─ Render Web Service (Docker, single origin)
       ├─ FastAPI serves built frontend (/app/frontend/dist) — same origin, first-party cookies
       ├─ uvicorn backend.main:app --workers 1 on $PORT
       ├─ PostgreSQL ─────────────► Supabase Session Pooler (5432, sslmode=require)
       │                              └─ 17 app tables, RLS deny-all for Data API roles
       └─ Private object storage ─► Supabase Storage bucket "documents" (S3-compatible SigV4)
                                      └─ server-side keys only; short-lived signed GETs after owner check

Local-only (NOT on Render): Ollama/TinyLlama on 127.0.0.1:11434.
Production extraction: embedded-text rules (+ OCR where available), optional Gemini (off by default).
```

Key properties: direct PostgreSQL connectivity (no Supabase Data API/REST dependency — verified by code scan: no `rest/v1`, PostgREST, GraphQL, `service_role`, anon-key, or Supabase-client usage in backend/frontend); state lives in Supabase (DB + bucket), container filesystem is disposable temp space only.

## 2. Exact Render service settings

| Setting | Recommended value | Status |
|---|---|---|
| Service type | Web Service | NEEDS OPERATOR ACTION (create in 7C) |
| Runtime | Docker | PASS (Dockerfile verified) |
| Repository / branch | `Yogesh-004/carbonlens`, `main` | PASS (origin confirmed) |
| Dockerfile path | `/Dockerfile` (repo root) | PASS |
| Region | **Singapore** (closest to Supabase `ap-southeast-1`) | NEEDS OPERATOR ACTION (confirm availability/choice) |
| Instance type | Free | PASS with limitations in §9 |
| Root directory | `/` (repo root) | PASS |
| Build/start command | none — Dockerfile `CMD` binds `${PORT:-8000}`, 1 worker, exec form | PASS |
| Health check path | `/api/health` | PASS (local container smoke: HTTP 200) |
| Persistent disk | **None** — state is external (PostgreSQL + bucket); only temp extraction uses `UPLOAD_DIR=/data/uploads` | PASS (Free has no reliable persistent disk; uploads originals live in the bucket, temp files are cleaned by `materialize`) |
| Auto-deploy | Recommend **manual deploy** for the first release; enable auto-deploy only after the §7 smoke passes | NEEDS OPERATOR ACTION |

Local Docker evidence (this phase): fresh `docker build -t carbonlens-msme:phase7b .` **PASS** (944 MB disk / ~220 MB content class; one benign BuildKit warning suggesting env vars are secrets — the flagged `CARBONLENS_REQUIRE_AUTH` is a non-secret boolean) and a production-mode container smoke **PASS** (`/api/health` 200 `environment=production, auth_required=true` on `$PORT`; frontend root 200; container removed after). The older local `phase-5h` image predates Phase 6B fixes — Render must build from the repo commit, not that image.

## 3. Environment-variable checklist (only variables the code reads)

Placeholders only below. **Never paste real secrets into chat/Git.**

| Variable | Required | Purpose | Safe example |
|---|---|---|---|
| `DATABASE_URL` | **Yes (secret)** | Supabase Session Pooler URI (port 5432); percent-encode password | `postgresql://postgres.<ref>:<percent-encoded-password>@aws-1-ap-southeast-1.pooler.supabase.com:5432/postgres` |
| `APP_ENV` | **Yes** | Production mode (Dockerfile default; set explicitly in Render too) | `production` |
| `CARBONLENS_REQUIRE_AUTH` | **Yes** | Force login for protected routes (Dockerfile default) | `true` |
| `CARBONLENS_COOKIE_SECURE` | **Yes** | Secure session cookie over HTTPS (Dockerfile default) | `true` |
| `CARBONLENS_SESSION_TTL_DAYS` | Recommended | Session lifetime 1–30 days | `7` |
| `STORAGE_BACKEND` | **Yes** | Select private Supabase storage | `supabase` |
| `SUPABASE_URL` | **Yes** | S3 endpoint host or full endpoint (trailing `/storage/v1/s3` stripped) | `https://<ref>.storage.supabase.co/storage/v1/s3` |
| `SUPABASE_S3_ACCESS_KEY` | **Yes (secret)** | Server-side S3 access key ID (Storage → S3) | `<PASTE_IN_RENDER_ONLY>` |
| `SUPABASE_S3_SECRET_KEY` | **Yes (secret)** | Server-side S3 secret (shown once; backend only) | `<PASTE_IN_RENDER_ONLY>` |
| `SUPABASE_STORAGE_BUCKET` | **Yes** | Private bucket name | `documents` |
| `SUPABASE_S3_REGION` | **Yes** | Region copied from Storage → S3 page | `ap-southeast-1` |
| `SUPABASE_SIGNED_URL_TTL_SECONDS` | Recommended | Signed download lifetime (1–604800) | `300` |
| `CORS_ORIGINS` | **Yes** | Exact public origin once the Render URL exists (never `*`) | `https://<service>.onrender.com` |
| `UPLOAD_DIR` | Recommended | Temp extraction scratch (ephemeral) | `/data/uploads` |
| `DOCUMENT_PROVIDER` | Recommended | Production extraction provider | `local` |
| `DOCUMENT_ALLOW_EXTERNAL` | **Yes if Gemini used** | Gate for external (Gemini) extraction | `false` (default recommendation) |
| `MAX_UPLOAD_BYTES` | Optional | Upload cap (default 10 MiB) | `10485760` |
| `GEMINI_API_KEY` | Optional (secret) | Only if Gemini extraction is chosen | `<PASTE_IN_RENDER_ONLY>` |
| `GEMINI_MODEL` | Optional | Gemini model when enabled | `gemini-2.5-flash` |
| `CARBONLENS_CLAIM_CODE` | Optional (secret) | Legacy-business claim code; leave empty on the fresh Supabase DB | *(empty)* |
| `CARBONLENS_SESSION_COOKIE` | Optional | Session cookie name (default) | `cl_session` |
| `CARBONLENS_COOKIE_SAMESITE` | Optional | Cookie SameSite (default) | `lax` |
| `CARBONLENS_AUTH_RATE_ATTEMPTS` / `CARBONLENS_AUTH_RATE_WINDOW` | Optional | Login rate limit (defaults 10 / 300s) | `10` / `300` |
| `CARBONLENS_SERVE_FRONTEND` | Dockerfile default | Serve built frontend same-origin | `true` (image default; do not override) |
| `FRONTEND_DIST` | Dockerfile default | Built frontend path in image | `/app/frontend/dist` (image default) |
| `PORT` | Render-injected | Bind port — **do not set manually** | *(Render sets it)* |
| `OLLAMA_MODEL` | **Not for Render** | Localhost Ollama only; code hardcodes `127.0.0.1:11434` | *(leave unset on Render)* |
| `LOCAL_OCR_ENGINE` | Optional | OCR engine selection where binaries exist; the production image bundles no Tesseract (see §6) | `auto` |

Values that must be obtained at deploy time: `DATABASE_URL` + S3 key pair copied from Supabase by the operator into Render (never via chat); `CORS_ORIGINS` after the service URL/subdomain is chosen; `GEMINI_API_KEY` only if that option is chosen.

## 4. Supabase configuration (verified this phase, SELECT-only)

| Item | Result |
|---|---|
| Project `carbonlens-msme` (ref `oivzhjvdcluugmievjtf`), Session Pooler 5432, `sslmode=require` | **PASS** |
| 17 public tables, RLS enabled 17/17, no policies (deny-all non-owner) | **PASS** |
| `anon`/`authenticated` table grants | **PASS** (0) |
| Bucket `documents` private (`public=false`), storage policies 0 | **PASS** |
| Client→pooler TLS (`ssl_in_use` under `require`) | **PASS** |
| Pooler→PostgreSQL `pg_stat_ssl` | **PASS at migration precheck** (`ssl=true`, TLSv1.3, 256-bit); earlier observations varied by leg/mode — see Phase 6C report |
| Data API master toggle OFF | **BLOCKED → NEEDS OPERATOR ACTION**: cannot be read programmatically here (no Supabase CLI/access token; unauthenticated REST probes return gateway 401 before PostgREST). Operator confirms in Dashboard → Integrations → Data API. SQL deny-all already protects tables regardless. |
| App↔Data API independence | **PASS** — code scan: no REST/PostgREST/GraphQL/service-role/anon-key/Supabase-client usage; backend uses direct PostgreSQL + S3-signed storage only |

## 5. AI inference strategy for production

| Option | Verdict |
|---|---|
| **A. Rules + embedded-text extraction (recommended default)** | **PASS** — `DOCUMENT_PROVIDER=local`, `DOCUMENT_ALLOW_EXTERNAL=false`. Works on Render Free with no keys/cost; human review required before confirmation (existing behavior). Scanned-image OCR is limited in the current image (`ocr_available=false` in container smoke; no Tesseract bundled) — digital PDFs + manual entry are the reliable path. |
| **B. Gemini (supported by code)** | **NEEDS OPERATOR ACTION** — requires `GEMINI_API_KEY` (secret, Render env only), `GEMINI_MODEL`, and `DOCUMENT_ALLOW_EXTERNAL=true`. The backend sends the document to Google (`generativelanguage.googleapis.com`, 90s timeout), so this is a privacy decision for customer bills, plus operator-checked Gemini quota/pricing. Off by default; do not enable silently. |
| **C. Separately hosted Ollama endpoint** | **BLOCKED (code change required)** — `tinyllama`/`ollama` providers hardcode `http://127.0.0.1:11434` (`backend/engines/document_providers.py`, `tinyllama_engine.py`); there is no configurable remote base URL or auth. Hosting Ollama remotely for 7C would need a code change + a paid/always-on host. Not recommended for the first Render deployment. |

Timeouts/fallbacks (existing behavior): Gemini/Ollama calls time out at 90s (TinyLlama chat 60s/page); failures surface as clear `503` extraction-unavailable with manual-entry guidance; TinyLlama output is evidence-validated and falls back to rules. **Production AI is not claimed working until a deployed inference/extraction request succeeds in the §7 smoke test.**

## 6. Production security audit

| Control | Result |
|---|---|
| Secure + HttpOnly cookies (production simulation) | **PASS** (`Secure`, `HttpOnly`, `SameSite=lax`, 7-day Max-Age) |
| HTTPS/HSTS/CSP in production mode | **PASS** (security headers middleware; Render terminates TLS) |
| Trusted proxy headers | **NEEDS OPERATOR ACTION (optional hardening)**: the image CMD does not pass uvicorn `--proxy-headers`; cookie flags are explicit so login still works, but `request.client.host` behind Render's proxy may collapse for rate-limit keys. Approve a one-line CMD change in 7C only if desired. |
| CORS restrictions | **PASS when configured** — production validation rejects `*`; set the exact Render origin |
| Auth required + owner-scoped access | **PASS** (Phase 7A suites: uniform 404 isolation) |
| Storage privacy (private bucket, signed URLs after owner check, no public URLs) | **PASS** |
| Secrets in frontend/logs | **PASS** — production bundle is same-origin (`VITE_API_URL` unset at build); no Supabase keys in frontend; health/log paths carry no secrets (tested) |
| Development defaults in production image | **PASS** — Dockerfile forces `APP_ENV=production`, auth, secure cookies; Render must not copy the local `backend/.env.supabase` development profile |
| DB pool/shutdown | **PASS** — bounded pool (5+2, pre-ping, recycle), exec-form PID 1 SIGTERM (Phase 5H graceful-stop verified) |
| OCR availability in image | **FAIL (known limitation)** — no Tesseract in the slim image; scanned-image OCR unavailable on Render until bundled (size/RAM tradeoff) or moved to an external service |

## 7. Deployment sequence (Phase 7C, after approvals)

1. Commit + push the Phase 7A/7B docs (and any approved hardening) to `main`. *(7B made no commit/push.)*
2. Operator confirms Supabase dashboard items: Data API OFF, bucket private, S3 keys + session-pooler URI copied into a password manager (never chat).
3. Operator creates the Render Web Service (Docker, repo `main`, Singapore, Free, health path `/api/health`), sets §3 env vars (including the chosen service hostname in `CORS_ORIGINS`).
4. First deploy; watch build/startup logs (advisory-locked startup is a no-op against the migrated schema; factor seed idempotent).
5. Smoke test (§8). Fix env/config (not data) and redeploy if needed.
6. Enable auto-deploy only after smoke passes.

**Smoke-test plan:** `GET /` 200 (frontend), `GET /api/health` healthy+connected+`auth_required=true`, register/login/logout over HTTPS (cookie `Secure`), create business, manual 1000 kWh → 675.0, upload synthetic TEST PDF → extract (expect rules extraction; Gemini only if enabled) → confirm, owner download 302→200 exact bytes, second account 404, duplicate 409, restart/redeploy persistence, logs free of secrets.

## 8. Rollback

- App: Render → redeploy previous commit/image (dashboard). No schema rollback needed (additive only).
- Config: revert env changes in Render; secrets rotation procedure in `PHASE_6B_SECURITY_REPORT.md`.
- Data: PostgreSQL/bucket state persists independently of the container; never `DROP`/`TRUNCATE` as rollback. Take a fresh `pg_dump` before 7C changes.

## 9. Costs & Free-tier limitations

| Item | Expectation |
|---|---|
| Render Web Service Free | $0; **spins down after inactivity** (cold start ~1 min on next visit), shared CPU / 512 MB RAM class, limited monthly hours, ephemeral filesystem (by design here). Measured app footprint (Phase 5H): idle ~94 MiB, API peak ~118 MB, steel inference peak ~176 MB — inside Free RAM, but keep the demo light. |
| Render build | Docker build from repo; image ~944 MB disk / ~220 MB content; build time several minutes (Node + pip stages). |
| Supabase Free | $0; DB 500 MB, storage 1 GB, egress 5 GB (+5 GB cached), project pauses after 1 week inactivity, **no automatic backups**, 1-day logs. |
| Gemini (optional) | Operator must check current Google pricing/quota before enabling; default off = $0. |
| Ollama remote (option C) | Would need a paid/always-on host — not in the 7C plan. |

## 10. Remaining operator actions (explicit approvals for Phase 7C)

| # | Action | Class |
|---|---|---|
| 1 | Confirm/commit decision: approve committing + pushing the Phase 7A/7B docs to `main` (working tree currently: README baseline fix + 7A/7B reports; HEAD `81a15a7` == `origin/main`) | **NEEDS OPERATOR ACTION** |
| 2 | Dashboard: confirm Data API OFF (or automatic-exposure OFF) | **NEEDS OPERATOR ACTION** |
| 3 | Synthetic-record cleanup decision (keep vs. approved deletion per Phase 6C §5) — no deletion in 7B | **NEEDS OPERATOR ACTION** |
| 4 | Choose AI mode for first deploy (recommended: `local` rules, Gemini OFF) | **NEEDS OPERATOR ACTION** |
| 5 | Optional: approve `--proxy-headers` CMD hardening line | **NEEDS OPERATOR ACTION** |
| 6 | Create the Render service and enter secrets from the password manager (never chat) | **NEEDS OPERATOR ACTION (7C)** |
| 7 | Accept Free-tier sleep/cold-start + Supabase pause behavior for the demo | **NEEDS OPERATOR ACTION** |

**Git audit (Step 1):** branch `main`, HEAD `81a15a79175853e87a66ed6859d627ae884fecd8` == `origin/main` (verified via `ls-remote`). Uncommitted Phase 7A leftovers only: `README.md` (baseline counts 115/136 → 123/144) and this plan's predecessor `docs/PHASE_7A_LOCAL_END_TO_END_TEST_REPORT.md` (untracked). No changes were discarded/reset. The working tree is safe to commit in 7C after approval — there are no code/config changes pending, only docs.
