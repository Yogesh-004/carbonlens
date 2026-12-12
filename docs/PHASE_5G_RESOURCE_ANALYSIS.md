# Phase 5G Resource Analysis — Render Free + Supabase Free

Estimates are grounded in measured artifact/package sizes from this
repository; the Docker image itself could not be built here (daemon not
running), so image size is an estimate, labelled as such. Free-tier limits
below are the commonly published values at preparation time and **must be
re-verified on the provider dashboards at provisioning time** — tier limits
change without notice.

## Measured footprint (this repo)

| Component | Size |
|---|---|
| Frontend production build (`frontend/dist`) | 0.72 MB |
| Steel model artifacts (`models/*.joblib` + JSON) | ≈4.9 MB |
| Reference data pack (`data/data`) | ≈7.6 MB total |
| Python packages (measured in venv): scipy 105 MB, pymupdf 55 MB, sklearn 44 MB, pandas 43 MB, numpy 33 MB, sqlalchemy 15 MB, reportlab 6 MB, fastapi/pydantic/psycopg ≈7 MB | ≈310 MB installed (plus transitive wheels) |
| Estimated final image (python:3.12-slim base + deps + app + dist) | **≈650–900 MB installed filesystem** (estimate; layers compress to roughly half) |

## Runtime estimates

| Item | Estimate | Notes |
|---|---|---|
| Idle RAM (uvicorn + FastAPI + SQLAlchemy pool 5) | ~120–200 MB | Without touching sklearn/pandas paths |
| Steel inference request | +100–250 MB transient | pandas+sklearn import on the subprocess path (`tools/infer_steel.py`); artifacts themselves are ≈5 MB |
| OCR (tesseract binary, if bundled) | +30–60 MB image, ~100–200 MB peak per scan | Not bundled today; PDF-text extraction needs ~50–100 MB |
| TinyLlama/Ollama | **Not feasible in-container on free tier** | 1B+ model + runtime ≫ free RAM; keep external/localhost-only (app already degrades gracefully) |
| Startup | ~5–20s cold (migrations on empty PG are sub-second; factor seeding trivial) | sklearn import is lazy (only steel inference routes) |
| CPU | Request handling is light; optimizer MILP and OCR are the only CPU bursts | Free-tier shared CPU is adequate for demo traffic |
| Database (Supabase Free) | 500 MB PostgreSQL storage allowance; demo-scale data (businesses, activities, passports JSON) is KB–low-MB | Pooled connections; watch connection counts |
| Object storage (Supabase Free) | 1 GB storage, 2 GB bandwidth/month class limits | 10 MB/upload cap ⇒ ~100 demo bills ≈ 1 GB ceiling — monitor; cleanup path needed for long-lived demos |
| Network egress (Render Free) | Metered monthly allowance | PDFs are generated on demand (small); scanned uploads dominate |

## Feature support matrix on the free tier

| Feature | Supported? | Notes |
|---|---|---|
| Auth + business isolation | Yes | Stateless sessions validated against PG |
| Carbon accounting, passport PDF, finance | Yes | Pure computation + ReportLab |
| PDF-text extraction (digital bills) | Yes | pymupdf/pypdf, low memory |
| Scanned-image OCR | **Marginal** | Needs tesseract in image (+size/RAM); Windows-OCR path is dev-machine-only. Without it: graceful 503 → manual entry |
| Steel forecast/anomaly replay | Yes (lazy) | sklearn in image; artifacts read-only |
| Steel live inference (`/steel-inference`) | Practically yes, slow first hit | Subprocess import cost on free CPU; keep demo-tolerant |
| TinyLlama/Ollama provider | **No** | Report unavailable gracefully (existing behaviour); run locally if needed |
| Textile forecasting | No (by design) | `insufficient_data` until real data clears the readiness gate |
| Multi-worker scaling | No | Single worker by design for SQLite→PG transition safety |

## Risks specific to free tiers

1. **Spin-down/sleep**: free web services sleep when idle → cold starts and
   occasional request latency; health checks mitigate but don't prevent.
2. **Ephemeral filesystem**: container writes vanish — hence PostgreSQL +
   object storage are mandatory, and local-disk uploads must never be the
   production path (`STORAGE_BACKEND=supabase` required in the checklist).
3. **Build limits**: image build needs registry access for base images and
   wheels; Render's build environment handles this, but the ≈700 MB image
   may approach free build-cache limits — measure the first real build.
4. **Connection limits**: Supabase free pooled connections are capped;
   the app's pool (5+2/process) is sized accordingly. Use the transaction
   pooler (6543) for the app and direct (5432) for migrations.
5. **Storage quotas**: demo uploads accumulate; set the signed-URL TTL low
   (300s default) and plan a retention/cleanup job before quotas bite.

## Bottom line

The application fits Render Free + Supabase Free for a **demonstration
deployment** with the steel replay and digital-PDF flows fully working,
OCR-on-scans and TinyLlama as the two features that cannot be reliably
supported on the free tier (both degrade gracefully today).
