# Phase 7C-2 — Final Deployment Preflight (Stage A)

Status: **STAGE A COMPLETE — awaiting explicit Stage B approval.** No Render service was created, nothing was deployed or exposed, no Supabase schema/data was modified, no synthetic records were deleted, and no Git commit/push or Docker publish was performed.

- Repository: `https://github.com/Yogesh-004/carbonlens`
- Branch: `main`
- Approved commit: `a28c8d4d104205fa2189383113c2759d9cb2f391`

No credentials, connection strings, signed URLs, or secret values are recorded here.

---

## 1. GitHub verification — PASS

| Check | Result |
|---|---|
| Branch | `main` |
| Local HEAD | `a28c8d4d104205fa2189383113c2759d9cb2f391` |
| `origin/main` (ls-remote) | `a28c8d4d104205fa2189383113c2759d9cb2f391` — identical |
| Working tree | **Clean** (`main...origin/main`, no modified/untracked files) |
| Dockerfile / deployment plan inspected | PASS (`Dockerfile`, `docs/PHASE_7B_RENDER_DEPLOYMENT_PLAN.md`) |

Render will build exactly this commit if Stage B deploys `main` at this HEAD.

## 2. Supabase verification — PASS (SELECT-only; toggle operator-reported)

| Item | Result | Evidence |
|---|---|---|
| Project `carbonlens-msme` (ref `oivzhjvdcluugmievjtf`) | **PASS** | Session Pooler username/host match the operator project |
| Session Pooler port 5432 | **PASS** | Configured URI port 5432 (session mode; not transaction 6543) |
| PostgreSQL TLS required | **PASS** | App engine injects `sslmode=require`; client `ssl_in_use=true`; migration-precheck `pg_stat_ssl` reported TLSv1.3/256-bit |
| Private bucket `documents` | **PASS** | `storage.buckets.public=false`; 0 storage policies |
| RLS on all 17 tables | **PASS** | `rls_enabled_tables=17`, forced=0, policies=0 (deny-all for non-owners) |
| Anonymous/authenticated grants revoked | **PASS** | Table grants 0/0; schema USAGE false/false; sequence grants 0 |
| Data API master toggle OFF | **NEEDS OPERATOR ACTION** | Operator has previously shown this setting; it is **not claimed saved** from here (no CLI/access token for programmatic readout). SQL deny-all already protects tables regardless of the toggle. |
| App independence from Data API | **PASS** | Code scan: no REST/PostgREST/GraphQL/service-role/anon-key/Supabase-client usage; direct PostgreSQL + SigV4 S3 only |

Residuals carried from Phase 6C: `service_role` bypass-by-design (keep key unissued/unexposed); managed `supabase_admin` default ACLs for `public` (app objects are created as `postgres`, whose defaults are revoked; dashboard toggle covers the rest).

## 3. Exact Render service configuration (Stage B values)

| Setting | Exact value | Status |
|---|---|---|
| Service name | `carbonlens-msme` | NEEDS OPERATOR ACTION (create in Stage B) |
| Type | Web Service | NEEDS OPERATOR ACTION |
| Source | GitHub repo above, branch `main`, commit `a28c8d4…` | PASS |
| Runtime | Docker | PASS |
| Dockerfile path | `Dockerfile` (repo root); Root Directory `/` | PASS |
| Region | **Singapore** — closest to Supabase `ap-southeast-1` (confirm availability in the Render picker at creation; Frankfurt/Oregon are workable fallbacks with higher latency) | NEEDS OPERATOR ACTION |
| Instance | **Free** | PASS with §8 limitations |
| Health check path | `/api/health` | PASS (container smoke HTTP 200) |
| Port | Render-injected `$PORT`; image CMD binds `${PORT:-8000}` on `0.0.0.0`, 1 worker, exec form (SIGTERM graceful) | PASS — do **not** set `PORT` manually |
| Start command | **None** (Dockerfile CMD; leave Render start command empty) | PASS |
| Pre-deploy command | None | PASS |
| Persistent disk | **None — do not attach.** Free web services do not provide a reliable persistent disk, and the app is designed for an ephemeral filesystem (see §6) | PASS (architecture) |
| Auto-deploy | Manual for first deploy; enable after smoke passes | NEEDS OPERATOR ACTION |

## 4. Production environment variables (from actual code)

Set these in the Render dashboard (secrets entered by the operator only). `Required` = startup/production validation or core function needs it.

| Variable | Required | Format / safe example | Obtained from |
|---|---|---|---|
| `DATABASE_URL` | **Yes (secret)** | Session-pooler URI, password percent-encoded: `postgresql://postgres.<ref>:<percent-encoded-password>@aws-1-ap-southeast-1.pooler.supabase.com:5432/postgres` | Supabase Dashboard → Connect → Session pooler |
| `APP_ENV` | **Yes** | `production` (also image default) | — |
| `CARBONLENS_REQUIRE_AUTH` | **Yes** | `true` (image default) | — |
| `CARBONLENS_COOKIE_SECURE` | **Yes** | `true` (image default) | — |
| `CARBONLENS_SESSION_TTL_DAYS` | Recommended | `7` (1–30) | — |
| `CARBONLENS_SESSION_COOKIE` | Optional | `cl_session` (default) | — |
| `CARBONLENS_COOKIE_SAMESITE` | Optional | `lax` (default) | — |
| `CARBONLENS_AUTH_RATE_ATTEMPTS` / `CARBONLENS_AUTH_RATE_WINDOW` | Optional | `10` / `300` (defaults) | — |
| `CARBONLENS_CLAIM_CODE` | Optional (secret) | Empty on the fresh Supabase DB; set only to issue a claim | Operator-generated |
| `CORS_ORIGINS` | **Yes** | Exact service origin, never `*`: `https://carbonlens-msme.onrender.com` (adjust to the assigned hostname) | Known once service name/hostname is chosen — set **before** first deploy |
| `STORAGE_BACKEND` | **Yes** | `supabase` | — |
| `SUPABASE_URL` | **Yes** | `https://<ref>.storage.supabase.co/storage/v1/s3` (full endpoint accepted/stripped) | Supabase → Storage → S3 |
| `SUPABASE_S3_ACCESS_KEY` | **Yes (secret)** | Access Key ID | Supabase → Storage → S3 (operator-entered in Render only) |
| `SUPABASE_S3_SECRET_KEY` | **Yes (secret)** | Secret Access Key (shown once) | Supabase → Storage → S3 (operator-entered in Render only) |
| `SUPABASE_STORAGE_BUCKET` | **Yes** | `documents` | Existing bucket |
| `SUPABASE_S3_REGION` | **Yes** | `ap-southeast-1` (copy from S3 page, not a guess) | Supabase → Storage → S3 |
| `SUPABASE_SIGNED_URL_TTL_SECONDS` | Recommended | `300` (1–604800) | — |
| `UPLOAD_DIR` | Recommended | `/data/uploads` (ephemeral temp extraction only) | — |
| `DOCUMENT_PROVIDER` | **Yes (first deploy)** | `local` (rules/embedded-text) | — |
| `DOCUMENT_ALLOW_EXTERNAL` | **Yes (first deploy)** | `false` (Gemini/external OFF) | — |
| `MAX_UPLOAD_BYTES` | Optional | `10485760` (default 10 MiB) | — |
| `GEMINI_API_KEY` | Optional (secret) | Leave **unset** for first deploy | Google AI Studio (only if later approved) |
| `GEMINI_MODEL` | Optional | `gemini-2.5-flash` (only with the above) | — |
| `LOCAL_OCR_ENGINE` | Optional | `auto` (image has no Tesseract; see §7) | — |
| `CARBONLENS_SERVE_FRONTEND` / `FRONTEND_DIST` | Image defaults — do not override | `true` / `/app/frontend/dist` | Dockerfile |
| `PORT` | Render-injected — do not set | — | Render |

Production validation (`validate_production_config`) will refuse to boot if auth/secure-cookie/CORS/TTL/Supabase-storage requirements are unmet — a wrong env fails fast instead of serving insecurely.

## 5. AI configuration (first deployment)

| Item | Setting | Status |
|---|---|---|
| Provider | `DOCUMENT_PROVIDER=local` (rules + embedded PDF text; OCR where available) | **PASS** |
| Gemini | OFF (`GEMINI_API_KEY` unset, `DOCUMENT_ALLOW_EXTERNAL=false`) | **PASS** (privacy/cost-safe default) |
| TinyLlama/Ollama on Render | **Not available and not claimed** — providers hardcode `127.0.0.1:11434`; local Ollama integration is preserved for local use only | **BLOCKED for Render (by design)** |
| Fallback behavior | Missing/unavailable inference → clear error + manual entry; rule-extracted values still require human confirmation | **PASS** (Phase 7A verified) |
| Paid inference infra | None introduced | **PASS** |

## 6. Storage & persistence implications

- **PostgreSQL (Supabase)** holds all durable metadata (users, sessions, businesses, activities, emissions, documents metadata, factors). Survives redeploys/spin-downs.
- **Bucket `documents` (private)** holds originals; DB stores only `<business_id>/<uuid>_<safe_name>` keys. Survives container replacement.
- **Container filesystem is ephemeral** (no persistent disk on Free): `UPLOAD_DIR` temp files are deleted after extraction (`materialize` cleanup); per-business baseline artifacts under `models/` may reset and are recomputed. This matches the architecture — **no persistent disk is required**.
- SQLite is never used in production when `DATABASE_URL` is set.

## 7. Production security review

| Control | Result |
|---|---|
| HTTPS + HSTS/CSP (production mode) | **PASS** (Render terminates TLS; app emits HSTS/CSP in production) |
| Secure/HttpOnly/SameSite cookies | **PASS** (production simulation verified attributes) |
| Trusted proxy handling | **NEEDS OPERATOR ACTION (optional)**: image CMD lacks uvicorn `--proxy-headers`. Explicit `Secure` cookies work regardless; client-IP-based rate limiting may see the Render proxy IP. Proposed 7C hardening (separate approval, one-line Dockerfile CMD change): add `--proxy-headers`. No code was changed in Stage A. |
| Authentication required, owner-scoped 404s | **PASS** (Phase 7A suites) |
| Production CORS | **PASS when set** to the exact Render origin; `*` is rejected at startup |
| Storage privacy | **PASS** (private bucket, owner check before signing, no public URLs) |
| Secrets in frontend/logs | **PASS** (same-origin bundle when `VITE_API_URL` unset at Docker build; no credential logging) |
| Development defaults | **PASS** — image defaults to production; local `backend/.env.supabase` development profile must **not** be copied to Render |
| OCR in production image | **FAIL (known limitation)** — `ocr_available=false` in container smoke (no Tesseract bundled); scanned-image OCR unavailable until bundled externally/later phase. Digital-PDF text extraction works. |

## 8. Expected Free-tier limitations

- **Sleep/cold start:** free web services spin down when idle; first request after idle pays a cold start (build/boot ≈ tens of seconds to ~1 minute). First-visit health checks during deploy can look slow — allow for it.
- **Resources:** shared CPU / 512 MB-class RAM (measured app use ~94 MiB idle, ~118 MB API peak, ~176 MB steel inference — fits, keep demo light); monthly free hours/build limits apply per Render's current terms.
- **Build:** Docker build (Node + pip) takes several minutes; image ~944 MB disk class.
- **Supabase Free:** DB 500 MB, storage 1 GB, egress 5 GB (+5 GB cached), pause after 1 week inactivity, no automatic backups (use the Phase 6C/6D dump procedure), 1-day logs.
- **Cost of this plan: $0** (Render Free + Supabase Free; Gemini/Ollama OFF).

## 9. Exact operator actions before Stage B

1. **Dashboard:** confirm Data API OFF (or automatic-exposure OFF) for `carbonlens-msme`. *(Toggle itself: NEEDS OPERATOR ACTION.)*
2. **Decide synthetic cleanup:** keep the Phase 6B/6C synthetic rows, or separately approve the FK-safe deletion plan (Phase 6C §5). No deletion has occurred.
3. **Decide AI mode:** recommended first deploy = `local` rules, Gemini OFF (already the plan above).
4. **(Optional)** Approve the `--proxy-headers` Dockerfile hardening line.
5. **Create the Render service** with §3 settings and enter §4 secrets yourself in the Render dashboard (never via chat).
6. **Explicitly approve Stage B deployment** in chat after reviewing this report.

## 10. Final checklist

| Gate | Status |
|---|---|
| GitHub HEAD/clean tree verified | **PASS** |
| Supabase DB/RLS/bucket/TLS verified | **PASS** |
| Data API toggle | **NEEDS OPERATOR ACTION** |
| Render configuration prepared | **PASS** (values exact; creation pending approval) |
| Environment variables prepared (placeholders) | **PASS** |
| AI first-deploy mode (local rules, external OFF) | **PASS** |
| Security audit | **PASS** (OCR-in-image FAIL + proxy-headers optional noted) |
| Backup/restore readiness | **PASS** (Phase 6C/6D evidence) |
| Stage B deployment | **BLOCKED pending explicit operator approval** |

**STOP — Stage A complete.** Awaiting explicit Stage B approval. No service was created and nothing was deployed or exposed.
