# CarbonLens MSME production image (Phase 5H).
# Single origin: FastAPI serves the built frontend from /app/frontend/dist.
# State belongs to PostgreSQL + object storage injected via env; the container
# filesystem is disposable (see docs/PHASE_5G_DATABASE_STORAGE_PLAN.md).
# Base images are pinned to digests for reproducible builds.

FROM node:22-alpine@sha256:2dcba0c1231f6aeb65339ab6c76a46f4c1e5f697de5a48243abdcbf50edbc498 AS frontend-build
WORKDIR /build
# Playwright is a devDependency of the local browser test suite, not of the
# Vite build; skip downloading browsers during the image build.
ENV PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# VITE_API_URL must stay unset so the production bundle calls the same origin.
RUN npm run build

FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    APP_ENV=production \
    CARBONLENS_REQUIRE_AUTH=true \
    CARBONLENS_COOKIE_SECURE=true \
    CARBONLENS_SERVE_FRONTEND=true \
    FRONTEND_DIST=/app/frontend/dist
# DATABASE_URL / STORAGE_BACKEND / SUPABASE_* / UPLOAD_DIR / PORT are injected
# by the host (Render env vars). No VOLUME: the runtime filesystem is
# ephemeral by design.
WORKDIR /app
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

# Non-root runtime account. backend/ and models/ stay writable by the app user
# so the per-business baseline artifact and the SQLite fallback still work when
# the host does not override DATABASE_URL.
RUN groupadd --system --gid 10001 carbonlens \
 && useradd --system --uid 10001 --gid carbonlens --no-create-home --home-dir /app carbonlens \
 && mkdir -p /app/backend/uploads /app/models /data/uploads \
 && chown -R carbonlens:carbonlens /app/backend /app/models /data

COPY --chown=carbonlens:carbonlens backend/ ./backend/
COPY --chown=carbonlens:carbonlens models/ ./models/
COPY data/ ./data/
COPY tools/ ./tools/
COPY train_models.py ./train_models.py
COPY --from=frontend-build /build/dist ./frontend/dist

USER carbonlens
EXPOSE 8000
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/api/health', timeout=4)"
# Exec-form CMD; with `exec`, uvicorn replaces the shell and becomes PID 1 so
# SIGTERM reaches it and shutdown is graceful. $PORT is injected by Render.
CMD ["sh", "-c", "exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
