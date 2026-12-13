# Phase 7C-2 — Deployment Report (Stage B)

Status: **DEPLOYED AND VERIFIED LIVE.** First Render deployment succeeded after correcting the `DATABASE_URL` scheme in the dashboard.

- Live URL: https://carbonlens-msme.onrender.com
- Service: Render Web Service `carbonlens-msme` (srv-dceo7i6gekts73cgosr0), Docker, Singapore, Free plan
- Source: `main` @ `a28c8d4d104205fa2189383113c2759d9cb2f391`
- Database/Storage: existing Supabase project (Session Pooler 5432 + private `documents` bucket)
- AI mode: local rules, Gemini/external OFF (per operator decision)

No credentials, signed URLs, or secret values are recorded here. This report is uncommitted (no Git authorization was requested for it in Stage B).

---

## Deployment history

| Deploy | Trigger | Outcome |
|---|---|---|
| `dep-dceo7j6gekts73cgov50` | First Deploy | **FAIL** — exit 3, psycopg `UnicodeError: label empty or too long` (malformed `DATABASE_URL` host from unencoded password characters) |
| `dep-dceog0ss728c738tbmt0` | Environment updated | **FAIL** — `FATAL: password authentication failed for user "postgres"` (password segment still incorrect) |
| `dep-dceok6vf3r2c73dcghtg` | Environment updated | **FAIL** — `NoSuchModuleError: Can't load plugin: sqlalchemy.dialects:gresql` (value had lost its `post` prefix → scheme `gresql`) |
| `dep-dceon8eq1p3s73f807u0` | Environment updated (scheme repaired in-page to `postgresql`, length 111 preserved) | **PASS — Deploy succeeded \| Live** |

Root-cause chain was entirely in the manually entered `DATABASE_URL` value; no application code, schema, or data was changed to work around it. The final repair corrected only the scheme prefix in the dashboard field (value never printed) and saved via “Save, rebuild, and deploy”.

## Smoke-test results (live, synthetic data)

| # | Test | Result | Evidence |
|---|---|---|---|
| 1 | Frontend root | **PASS** | HTTP 200 at `/` |
| 2 | `/api/health` | **PASS** | 200, `status=healthy`, `database=connected`, `environment=production`, `auth_required=true`, `gemini_configured=false`, `ocr_available=false` (known image limitation) |
| 3 | Register owner | **PASS** | 201 |
| 4 | Session cookie flags | **PASS** | `HttpOnly`, `Secure`, `SameSite=lax` all present over HTTPS (an initial script assertion had a case-sensitivity bug; the per-attribute header checks all returned true) |
| 5 | `/api/auth/me` | **PASS** | Authenticated after register |
| 6 | Logout + protected state | **PASS** | 200; `/me` unauthenticated after |
| 7 | Login owner | **PASS** | 200 |
| 8 | Register stranger | **PASS** | 201 |
| 9 | Business creation | **PASS** | 201 |
| 10 | Foreign business access | **PASS** | 404 |
| 11 | Manual activity (1000 kWh) | **PASS** | 201 |
| 12 | Emissions calculation | **PASS** | Overview `emissions_tco2e=0.675` (675.0 kg CO₂e) |
| 13 | Document upload (synthetic PDF) | **PASS** | 201 |
| 14 | Object-key persistence | **PASS** | DB `stored_path` is a relative `<business_id>/<uuid>_<name>` key (verified by SELECT; upload response omits the field, hence the DB check) |
| 15 | AI-unavailable fallback | **PASS** | TinyLlama extract on Render → 200, `provider=local_rules_fallback`, `inference_executed=false` (no Ollama in container, rules took over) |
| 16 | Local extraction | **PASS** | 200, 1200.0 kWh extracted |
| 17 | Owner download | **PASS** | 302 to signed URL (`X-Amz-Expires=300`, no public path) → 200 exact bytes |
| 18 | Foreign download | **PASS** | 404 |
| 19 | Duplicate upload | **PASS** | 409 |
| 20 | Passport generate + PDF | **PASS** | 201 with ID; PDF endpoint 200, `%PDF` magic, 8,309 bytes |
| 21 | Log secret scan | **PASS** | Dashboard logs: 0 occurrences of `DATABASE_URL`, `SUPABASE_S3_SECRET`, `password=`, or `postgresql://` |
| 22 | Test-object cleanup | **PASS** | Smoke Storage object deleted (HEAD exists=false); DB rows retained per operator decision |

## Configuration as deployed

- Render: Web Service, Docker (repo `Dockerfile`), Singapore, **Free** ($0/mo, 0.1 CPU / 512 MB), health path `/api/health`, no persistent disk (state is external: PostgreSQL + private bucket; container FS is temp-only).
- Env: production profile (`APP_ENV=production`, auth required, secure cookies, strict CORS to the service origin, `STORAGE_BACKEND=supabase`, bucket `documents`, region `ap-southeast-1`, signed TTL 300, `DOCUMENT_PROVIDER=local`, `DOCUMENT_ALLOW_EXTERNAL=false`, Gemini unset).
- `--proxy-headers`: **not** enabled (operator condition: only with verified trusted-proxy config). Post-deploy logs show the Render proxy IP (`10.27.69.11`) as the client, confirming forwarded headers exist; enabling uvicorn proxy headers remains an optional follow-up requiring its own approval + redeploy.
- Supabase: Data API OFF (operator-confirmed), RLS deny-all (17/17), anon/authenticated grants revoked, bucket private — unchanged by this deployment.

## Known limitations (unchanged)

- Free tier spins down when idle (cold start ~1 min); Supabase Free pauses after 1 week inactivity.
- Scanned-image OCR unavailable in the production image (`ocr_available=false`); digital-PDF text extraction + manual entry are the reliable paths.
- TinyLlama/Ollama is local-only; production AI = rules (+ optional Gemini if later approved).
- Synthetic records (Phase 6B/6C + this smoke run) are retained in Supabase per operator decision; their Storage objects were deleted during verification.

## Rollback

Render → previous deploy (any failed deploy never replaced the live runtime; current live = `dep-dceon8eq1p3s73f807u0`). Env/config rollback via dashboard; no data/schema rollback needed (additive only). Fresh `pg_dump` procedure: see `PHASE_6C_SECURITY_BACKUP_READINESS.md`.

**Deployment verified live at https://carbonlens-msme.onrender.com** — health, auth, business, emissions (675.0), document lifecycle, isolation (404), duplicate handling (409), passport PDF, and log hygiene all PASS.
