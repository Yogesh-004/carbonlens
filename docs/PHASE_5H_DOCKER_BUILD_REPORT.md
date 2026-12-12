# Phase 5H — Docker Build Report

Status: **production image built and verified locally.** Nothing was pushed to
Docker Hub, no Render/Supabase account or service was created, and no external
system was contacted.

Environment: Docker Desktop 4.82.0 (engine 29.6.1, linux/amd64, 16 CPU,
7.6 GiB RAM), Node 22.24.0 in the build stage, Python 3.12.16 in the runtime
stage. Build log: `tmp/phase5h-build.log` (git-ignored).

## 1. Files inspected

| Area | Files |
|---|---|
| Container | `Dockerfile`, `docker-compose.yml`, `.dockerignore` (was missing) |
| Python deps | `backend/requirements.txt`, `backend/requirements-test.txt`, `backend/requirements-ocr-paddle.txt` |
| Startup / health | `backend/main.py` (lifespan, `/api/health`, static mount), `backend/config.py`, `backend/migrations.py`, `backend/seed.py` |
| Database | `backend/database.py`, `backend/models/database_models.py` |
| Storage | `backend/storage.py`, `backend/routes/documents.py`, `backend/engines/document_engine.py` |
| Auth | `backend/routes/auth.py`, `backend/security.py` |
| Frontend | `frontend/package.json`, `frontend/vite.config.js`, `frontend/index.html`, `frontend/src/api.js`, `frontend/dist` |
| Docs / context | `README.md`, `docs/PHASE_5G_*.md`, `.gitignore`, `data/`, `models/`, `tools/` |
| Runtime path usage | `backend/engines/industrial_engine.py` (lazy sklearn/joblib, per-business baseline artifact), `backend/routes/analytics.py` (steel inference subprocess) |

## 2. Findings and fixes

Confirmed by inspection first, then by an actual build/run — every item below
was a real defect or gap, not a cosmetic change.

| # | Finding | Fix |
|---|---|---|
| 1 | **No `.dockerignore`.** Build context contained `.venv`, `backend/carbonlens.db`, `backend/uploads/`, `logs/`, `test-artifacts/`, `node_modules`, `.git`. | Added `.dockerignore` excluding VCS, venv, caches, `.env*`, databases, uploads, logs, tests/docs/artifacts, and frontend build output. |
| 2 | **`frontend/package-lock.json` did not exist**, so `npm ci` could never succeed. | Generated a lockfile from a clean directory (no pre-existing `node_modules`, which otherwise produced an incomplete lock missing all rollup native optional packages). |
| 3 | **Invalid Dockerfile health check**: `HEALTHCHECK ... CMD-SHELL` is Compose syntax; the Dockerfile parser rejects it (`Unknown type "CMD-SHELL"`). It had never been exercised because the daemon was down in Phase 5G. | `HEALTHCHECK ... CMD python -c "..."`; added `--start-period=30s`. |
| 4 | Image ran as **root**. | Dedicated `carbonlens` user/group, UID/GID 10001; `USER carbonlens`. |
| 5 | A fresh named volume at `/data` is root-owned, so the non-root process could not create the SQLite fallback (`unable to open database file`). | `mkdir -p /data/uploads` in the image and `chown` to the runtime user, so a new volume inherits writable ownership. |
| 6 | **`*.db` in `.dockerignore` does not match `backend/carbonlens.db`** (Docker patterns do not cross `/`), so the local SQLite database with real records was baked into the first fixed image. Caught by the image audit (`/app/backend/carbonlens.db` present). | Patterns changed to `**/*.db`, `**/*.db-*`; rebuilt; audit now reports zero databases. **This was the most important security finding of the phase.** |
| 7 | `pytest` was a runtime dependency (test-only). | Moved to `backend/requirements-test.txt` (which starts with `-r requirements.txt`); production image has no pytest/playwright. |
| 8 | Base images were floating tags. | Pinned by digest (see §3). |
| 9 | Playwright is a frontend devDependency; its postinstall can download browsers during `npm ci`. | `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1` in the frontend build stage (browsers are only used by the host-side test suite). |
| 10 | Stale comment claiming persistent state belongs on an image volume; `train_models.py` is required by steel inference and is intentionally kept. | Comments corrected; data/model requirements documented. |

Local dev and tests were not altered: SQLite remains the default database,
`UPLOAD_DIR` defaults to `backend/uploads`, and `STORAGE_BACKEND` defaults to
`local`. `docker-compose.yml` was not changed in this phase.

## 3. Pinned base images

| Stage | Image |
|---|---|
| Frontend build | `node:22-alpine@sha256:2dcba0c1231f6aeb65339ab6c76a46f4c1e5f697de5a48243abdcbf50edbc498` |
| Runtime | `python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64` |

Both digests were pulled and confirmed locally. They are multi-arch manifest
digests; Docker selected `linux/amd64`.

## 4. Build command and result

```powershell
docker build --progress=plain -t carbonlens-msme:phase-5h .
```

- **Result: success** (final image ID `790c9fbd897c`).
- Frontend: `npm ci` + `vite build` succeeded; final bundle emitted
  `dist/index.html` + `dist/assets/*` (0.8 MB).
- Backend dependencies: `pip install --no-cache-dir -r backend/requirements.txt`
  succeeded (fastapi, uvicorn, SQLAlchemy, pandas, numpy, scikit-learn, scipy,
  joblib, reportlab, PyMuPDF, google-genai, pypdf, psycopg[binary], httpx).
- No private indexes or credentials used.

### Image size

| Measure | Value |
|---|---|
| `docker images` size | **944 MB** (sum of layer disk usage) |
| `docker system df -v` | 758.5 MB unique + 185.3 MB shared |
| `docker image inspect .Size` (containerd store) | 220,491,253 bytes (~210 MiB) |

Both figures are reported because the containerd image store accounts
compressed content separately from layer disk usage. The image is large mainly
because scipy (~105 MB), pandas (~43 MB), scikit-learn (~44 MB), NumPy (~33 MB)
and PyMuPDF (~55 MB) are installed uncompressed; these are required for the
steel engine, PDF extraction and PDF passports. Models add only ~5 MB, the
data pack ~2.9 MB, the frontend 0.8 MB.

### Build warnings

1. `SecretsUsedInArgOrEnv: Do not use ARG or ENV instructions for sensitive
   data (ENV "CARBONLENS_REQUIRE_AUTH")` — **false positive**: the variable is a
   boolean authorization flag, not a secret. No secret value appears in any
   image layer or in `Config.Env`.
2. Vite: `Some chunks are larger than 500 kB after minification` — advisory
   from the existing Recharts bundle, not a build failure.

## 5. Startup and health

- Image CMD: `sh -c "exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"`.
  Exec-form JSON array; `exec` makes uvicorn PID 1, so `SIGTERM` reaches it.
- Health check: `python -c` request to `http://127.0.0.1:$PORT/api/health`
  every 30 s, 5 s timeout, 30 s start period, 3 retries.
- Measured start-to-healthy: **5.75 s** (fresh volume), 5.89 s on the first
  build, **5.58 s** after a restart.
- `docker inspect` reported `healthy`; the health endpoint returned HTTP 200
  with `database: connected`, `models_available: true`, `auth_required: true`,
  `environment: production`.

## 6. Unresolved issues / notes

- Only `linux/amd64` was built. A multi-arch publish would need
  `docker buildx build --platform linux/amd64,linux/arm64`.
- No CVE/vulnerability scan was run (Docker Scout/Trivy were not used); base
  images and Python wheels are current for the pinned digests.
- Scanned-image OCR is not available in the container (Tesseract is not
  bundled). Digital PDF text extraction works; scan OCR degrades to manual
  entry, as designed. This is a product limitation, not a build failure.
- TinyLlama/Ollama is not and should not be bundled; the app reports the
  provider unavailable and falls back to rules/manual entry.
- The image intentionally contains `train_models.py` and the 2.9 MB data pack
  because steel inference imports `train_models.build_features` and reads the
  UCI dataset from `data/`.

## 7. Verification summary

| Check | Result |
|---|---|
| Image builds from the repository Dockerfile | PASS |
| Frontend assets in image | PASS (`/app/frontend/dist/index.html`, `assets/`) |
| Same-origin app served by FastAPI | PASS |
| `$PORT` binding + health check | PASS |
| Non-root runtime user (UID 10001) | PASS |
| No database, `.env`, uploads, tests, docs, venv in image | PASS |
| Container verification (41 checks) | PASS |
| Browser verification (Chromium/Edge) | PASS |
| Restart persistence | PASS |
| Graceful shutdown | PASS (exit 0) |
| Backend regression suite | 115 passed |
| Full workflow suite | 136 PASS / 0 FAIL |

See `PHASE_5H_CONTAINER_VERIFICATION.md` and `PHASE_5H_SECURITY_REVIEW.md`.
