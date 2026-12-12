# Phase 5H — Security Review

Scope: the production image `carbonlens-msme:phase-5h` (ID `790c9fbd897c`) and
its local container run. No external service was contacted and no secret was
printed or committed.

## 1. Image content audit

Audit performed by running a read-only Python script inside the final image
(`tmp/image_scan.py`, mounted at `/scan.py`):

```
uid: 10001
user: carbonlens
forbidden_paths: []
dev_packages_present: []
secret_like_env_keys: []
uploads_entries: []
dist_entries: ['assets', 'index.html']
top_level: ['backend', 'data', 'frontend', 'models', 'tools', 'train_models.py']
backend_db_exists: False
dot_env_exists: False
python: 3.12.16
SCAN_VERDICT: PASS
```

The audit searches recursively for `*.db`, `*.db-journal`, `*.db-wal`,
`*.db-shm`, `.env*`, `.git`, `node_modules`, `tests`, `test-artifacts`, `docs`,
`__pycache__`, `*.pyc` and `.pytest_cache`, and checks installed distributions
and environment variable names.

### Issue found and fixed

The first fixed image contained **`/app/backend/carbonlens.db`** — the local
SQLite database with real records. Root cause: Docker's `.dockerignore` pattern
`*.db` does not match nested paths such as `backend/carbonlens.db`. Patterns
were changed to `**/*.db` and `**/*.db-*`; the image was rebuilt and the audit
now reports `backend_db_exists: False`, `forbidden_paths: []`.

This is why the build was repeated after the first successful run: the content
audit, not the build status, is the release gate.

## 2. Secrets

| Check | Result |
|---|---|
| `.env` / `.env.local` in image | None (`**/.env*` excluded, including `backend/.env.example`) |
| Git history / `.git` | Not copied |
| Credentials in `Config.Env` | None — only non-secret flags (`APP_ENV`, `CARBONLENS_*`, `FRONTEND_DIST`, `PYTHON*`, `PIP_*`) |
| Supabase / Gemini / database secrets | Never baked; injected by the host at runtime (Render env vars), read by `backend/config.py` |
| Build logs | No secret values; the single warning references an environment **variable name** |
| `GPG_KEY` in the Python base image | Public keys shipped by the official `python` image; not a credential |
| Local `.env` files | Excluded from the build context and not present in the final image |

Production configuration validation (`backend/config.py`) refuses to start when
`APP_ENV=production` with auth disabled, insecure cookies, wildcard CORS, or
Supabase storage selected without credentials. This was observed in practice:
the first test run with `CARBONLENS_COOKIE_SECURE=false` failed fast with
`Unsafe production configuration: CARBONLENS_COOKIE_SECURE must be true in
production (HTTPS).`

## 3. Runtime hardening

| Control | Status |
|---|---|
| Non-root user | UID/GID 10001 (`carbonlens`), verified with `id -u` = 10001 |
| No `VOLUME`/persistent-state assumption in image | Confirmed; state is on the mounted volume / external services |
| Signal handling | `exec uvicorn` as PID 1; graceful shutdown in 0.51 s, exit code 0 |
| Health check | Reads `$PORT`; no hard-coded port |
| Minimal runtime deps | No pytest, playwright or test-only packages in the image |
| Dev caches / tests / docs | Excluded |
| Docker socket / privileged mode | Not used |
| Frontend + API same origin | Enabled in production; cookies are first-party |

The app user needs write access to `backend/uploads`, `models/` (per-business
baseline artifact) and `/data` (SQLite fallback / temp materialization). These
are owned by UID 10001 and are the minimum writable paths. No application code
runs as root.

## 4. Authentication and authorization (container evidence)

| Control | Evidence |
|---|---|
| Authentication required in production | Anonymous `GET /api/businesses` → **401** |
| Session cookie | `HttpOnly; Secure; SameSite=lax; Max-Age=604800`, server-side hashed opaque token |
| Password storage | PBKDF2-HMAC-SHA256 (unchanged Phase 5 implementation) |
| Login validation | Correct password 200; wrong password 401 |
| Session revocation | Logout → `authenticated: false` on `/api/auth/me` |
| Cross-tenant business access | Stranger → **404** |
| Cross-tenant document listing | Stranger → **404** |
| Cross-tenant document download | Stranger → **404** (no signed URL minted) |
| Cross-tenant activity calculation | Stranger → **404** |
| Owner-only download (local storage) | Owner → 200, valid PDF bytes |
| Owner-only download (Supabase path) | Covered by automated route test: owner gets a 302 signed redirect only after ownership; stranger 404 with zero signing calls |
| Overview scoping | Owner sees exactly their own business |

Uniform 404s for foreign resources prevent resource-existence disclosure.
Browser verification confirmed that Microsoft Edge accepts and uses the Secure
session cookie on `http://localhost` with production flags enabled.

## 5. Residual risks / not covered

1. **No vulnerability scan** of base images or wheels (Docker Scout/Trivy were
   not run). Base images are pinned and current; run a scanner before public
   exposure.
2. **Single-process rate limiting** for auth attempts; adequate for one
   uvicorn worker on Render Free but not a distributed limiter.
3. **Ephemeral filesystem**: if `DATABASE_URL` is omitted in production, the
   app falls back to SQLite inside the container and data is lost on redeploy.
   The deployment checklist requires PostgreSQL and Supabase storage env vars.
4. **OCR on scans** is not available (Tesseract not bundled); this is a feature
   limitation, not a security issue. The endpoint fails closed/manual.
5. **TLS** is terminated by the hosting platform; `COOKIE_SECURE=true` and HSTS
   assume HTTPS. Local HTTP verification used explicit token replay, and a real
   browser check, rather than weakening production flags.
6. **Image size** (944 MB layer usage) increases pull time; not a security
   defect but worth noting for deploy latency.
7. The image is `linux/amd64` only; publishing multi-arch requires buildx.

## 6. Commands used for review

```powershell
docker run --rm -v "$PWD\tmp\image_scan.py:/scan.py:ro" `
  --entrypoint python carbonlens-msme:phase-5h /scan.py

docker inspect carbonlens-msme:phase-5h --format '{{json .Config.Env}}'
docker history carbonlens-msme:phase-5h
docker logs cl-5h-test
docker inspect cl-5h-test --format '{{.State.ExitCode}} {{.State.OOMKilled}}'
```

No secret values are reproduced in this report.
