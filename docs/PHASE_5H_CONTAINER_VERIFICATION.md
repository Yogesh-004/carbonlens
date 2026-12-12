# Phase 5H — Container Verification

Verified locally on the real image `carbonlens-msme:phase-5h`
(ID `790c9fbd897c`). All data below is synthetic; the project's local SQLite
database and uploads were never mounted or modified. The temporary container
and volume were deleted after the checks; the image was retained.

## 1. Run configuration

```powershell
docker run -d --name cl-5h-test -p 18000:8000 `
  -e PORT=8000 `
  -e DATABASE_URL=sqlite:////data/carbonlens.db `
  -e UPLOAD_DIR=/data/uploads `
  -e CORS_ORIGINS=http://localhost:18000 `
  -v cl-5h-data:/data `
  carbonlens-msme:phase-5h
```

- The image keeps `APP_ENV=production`, `CARBONLENS_REQUIRE_AUTH=true`,
  `CARBONLENS_COOKIE_SECURE=true`, `CARBONLENS_SERVE_FRONTEND=true` from the
  Dockerfile. Only the database path, upload directory and CORS origin were
  overridden for isolated local testing.
- `cl-5h-data` is a **temporary named volume**, created for this test and
  deleted afterwards. It is not the project database.
- Port 18000 was used on the host only to avoid colliding with local dev; the
  container itself listened on `PORT=8000`, exactly as configured.

### Secure-cookie testing note

`CARBONLENS_COOKIE_SECURE=true` is mandatory in production and startup
validation correctly refused to boot with it disabled. Plain-HTTP Python
clients (`http.cookiejar`) will not resend a `Secure` cookie, so the automated
API test extracts the session token from the `Set-Cookie` header and replays it
in a `Cookie` header. The cookie flags themselves (`HttpOnly; Secure;
SameSite=lax; Max-Age=604800`) are asserted. A **real browser** check
(Microsoft Edge via Playwright) confirms that a browser accepts and uses the
Secure cookie on `http://localhost`, where the app is a trusted origin.

## 2. Results

### Startup and health

| Check | Result |
|---|---|
| Container starts | PASS |
| Start-to-healthy (fresh volume) | **5.75 s** |
| Start-to-healthy (after restart) | **5.58 s** |
| Docker health status | `healthy` |
| `GET /api/health` | HTTP 200 |
| `database` | `connected` |
| `environment` | `production` |
| `auth_required` | `true` |
| `models_available` | `true` (steel artifacts present) |
| `version` | `0.3.0` |
| Unauthenticated `GET /api/businesses` | HTTP 401 |

### Application flows (41 assertions, all PASS)

| # | Requirement | Evidence |
|---|---|---|
| 1 | Registration works under production auth | `POST /api/auth/register` → 201, user payload returned |
| 2 | Login works | `POST /api/auth/login` → 200 |
| 3 | Wrong password rejected | → 401 |
| 4 | Session authenticates | `GET /api/auth/me` → `authenticated: true` |
| 5 | Session cookie is hardened | `HttpOnly; Secure; SameSite=lax; Max-Age=604800` |
| 6 | Business creation | `POST /api/businesses` → 201 |
| 7 | Activity creation | `POST /api/activities/manual` → 201 |
| 8 | Carbon calculation | 1000 kWh grid electricity → **675.0 kg CO₂** |
| 9 | Recommendation workflow | `POST /api/recommendations` → 200 with non-empty results |
| 10 | Document upload | `POST /api/documents/upload` (digital PDF) → 201 |
| 11 | Document extraction | `POST /api/documents/extract` (`provider=local`) → 200, billed units 1200 kWh |
| 12 | Owner download | `GET /api/documents/{id}/original` → 200, bytes start with `%PDF-` |
| 13 | Second account isolation — business | stranger → 404 |
| 14 | Second account isolation — documents | stranger → 404 |
| 15 | Second account isolation — download | stranger → 404 |
| 16 | Second account isolation — calculation | stranger → 404 |
| 17 | Personal overview scoping | owner sees exactly 1 business |
| 18 | Frontend served same-origin | `/` → 200 `text/html`, `#root` populated |
| 19 | API documentation | `/docs` → 200 |
| 20 | Logout | 200, session no longer authenticated |

### Real browser check (Chromium engine, Edge channel)

```
title: "CarbonLens MSME"
app_rendered: true
register: 201
me: { auth_required: true, authenticated: true }
cookie_secure: true
cookie_http_only: true
```

This confirms the SPA loads from the container and that same-origin
authentication works in a real browser with production cookie flags.

### Steel inference (heaviest engine path)

| Metric | Value |
|---|---|
| Endpoint | `GET /api/analytics/steel-inference?index=0` |
| Status | 200 |
| Latency (cold subprocess: pandas + scikit-learn import) | **1.68 s** |
| Result | steel domain, predicted 57.86 kWh, actual 51.41 kWh, anomaly band reported |
| Peak container memory during the request | **175.8 MB** |

No retraining occurs; the saved artifacts are loaded read-only.

### Restart persistence

After `docker restart`, the container was healthy in 5.58 s and the previously
created user, business, document and emission were intact:

- login → 200
- business found
- 1 document, download 200 with valid PDF bytes
- emissions summary: 675 kg CO₂, Scope 2, period 2026-01, coverage 1/1

This proves state lives on the mounted data volume (and, in production, in
PostgreSQL + object storage), not in the container layer.

### Graceful shutdown

```powershell
docker stop --time 30 cl-5h-test
```

- stop time: **0.51 s**
- exit code: **0**
- `OOMKilled: false`
- logs: `Shutting down` → `Waiting for application shutdown` →
  `Application shutdown complete` → `Finished server process [1]`

The `exec` CMD delivers `SIGTERM` to uvicorn as PID 1.

## 3. Resource measurements

| Metric | Measured |
|---|---|
| Image size | 944 MB as reported by `docker images`; 220,491,253 bytes in `image inspect` (containerd compressed accounting) |
| Idle memory (3 samples) | **94.31 MiB** |
| Idle CPU | 0.19–0.27 % |
| Peak memory during API workflow | **117.7 MB** (earlier run: 97.3 MB) |
| Peak memory during steel inference | **175.8 MB** |
| Startup to healthy | 5.6–5.9 s |
| Health-check reliability | Healthy across all runs/restarts; no failed probes in container logs |

These figures are comfortably below the Render Free 512 MB limit for the
demonstrated workflows. OCR on scanned images (Tesseract not bundled) and
TinyLlama were not exercised because they are not available in this image by
design.

## 4. Notes and limitations

- Only digital-PDF extraction was verified. Scanned-image OCR requires
  Tesseract to be added to the image and was **not** tested; the endpoint
  degrades to a 503/manual entry path.
- TinyLlama/Ollama is not in the image; `/api/local-model-status` reports it
  unavailable (verified in the backend suite).
- All verification ran on SQLite on a temporary volume to avoid any external
  dependency. Production uses `DATABASE_URL` (PostgreSQL) and
  `STORAGE_BACKEND=supabase`, unchanged from Phase 5G.
- The container and volume were removed after verification:
  `docker rm -f cl-5h-test`, `docker volume rm cl-5h-data`. The image remains
  locally for review; nothing was published.
