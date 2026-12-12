# CarbonLens MSME

**Measure. Analyze. Improve. Prove. Finance.**

CarbonLens turns an Indian MSME's real electricity bills, fuel records and
production data into an auditable carbon footprint, explains unusual energy
use, prioritizes cost-effective investments, tracks whether improvements
actually happened, and packages the evidence into a Carbon Passport and a
green-finance readiness checklist.

![Dashboard (desktop)](docs/assets/dashboard-desktop.png)

## The problem

Small manufacturers know their electricity bills are rising but cannot answer
four questions with evidence: *What is my footprint? Why did energy use spike?
Which improvement pays back first? Can I prove the improvement to a buyer or a
lender?* Generic calculators hide missing factors behind zeros, mix CO2 with
CO2e, guess savings percentages, and present steel-plant models as if they
understood a knitting unit. CarbonLens was built to refuse all of that.

## The solution — five connected engines

1. **Carbon Accounting** — period-matched CEA/IPCC factors with scope-correct
   CO2 vs CO2e labels, factor snapshots, formulas, blocked calculations
   explained (never zero-filled).
2. **Industrial Intelligence** — electricity intensity (kWh per unit of
   production) from period-matched records, own-baseline medians, textile
   data-readiness, same-process published benchmarks, and a clearly labelled
   steel-domain IsolationForest for statistical deviations (hypotheses, not
   fault diagnoses).
3. **Investment Optimizer** — constraint-aware selection (budget, eligibility,
   dependencies, mutual exclusion, overlap groups) over engineering estimates
   whose every input carries field-level provenance; pre-fill comes from
   confirmed business records, never invented defaults.
4. **Impact Tracking** — baseline-vs-actual redirects recomputed from stored
   records with identical methodology; signed reductions (increases stay
   increases), intensity tracked separately from absolute change.
5. **Carbon Passport & Green Finance** — an evidence-backed passport record
   (profile, scope-wise emissions, coverage, provenance, limitations) with a
   professional PDF, plus a documentation-readiness checklist that is
   explicitly *not* a credit score or approval probability.

Document intelligence (embedded PDF text → CPU OCR → rules, optional local
TinyLlama or Gemini) always requires human review before anything is
confirmed; missing values stay missing.

| | | |
|---|---|---|
| ![Dashboard (mobile)](docs/assets/dashboard-mobile.png) | ![Recommendations](docs/assets/recommendations.png) | ![Carbon Passport](docs/assets/carbon-passport.png) |

*All screenshots are genuine captures from the automated browser suite
(`run-tests.cmd`); demo data is explicitly labelled in-app.*

## Technology stack

- **Frontend**: React 19 + Vite, Recharts, hand-rolled CSS design system
  (`frontend/src/style.css`, documented in `docs/CARBONLENS_DESIGN_SYSTEM.md`).
- **Backend**: FastAPI + SQLAlchemy 2 + Pydantic v2, SQLite (additive
  migrations in `backend/migrations.py`), ReportLab PDFs, PyMuPDF/pypdf.
- **ML (saved artifacts, not retrained at runtime)**: HistGradientBoosting +
  IsolationForest trained on the UCI Steel Industry dataset (2018, 15-minute
  intervals) — a steel-domain demonstration, never presented as a textile model.
- **Document AI**: local rules/OCR by default; optional Ollama (localhost) or
  Gemini (API key) providers.

## Quick start (local)

```bat
:: Backend (Python 3.12)
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
copy backend\.env.example backend\.env
:: For the automated test suite (adds pytest and OCR test helpers):
:: .venv\Scripts\python.exe -m pip install -r backend\requirements-test.txt

:: Frontend (Node.js 20+)
cd frontend && npm install && cd ..

:: Start both servers (Windows)
start-local.cmd
```

Open http://127.0.0.1:5173 (API docs at http://127.0.0.1:8000/docs).
Full details, OCR notes and troubleshooting: [docs/SETUP.md](docs/SETUP.md).

### Guided Example

On the Overview page choose **Explore a Guided Example** to create an isolated,
clearly labelled example business and walk the full journey (bills →
carbon → energy intelligence → recommendations → optimizer → implementation →
passport → finance) with the real engines.

## Authentication & production mode

Local development runs in anonymous single-user mode (the historical default).
Production deployment **requires** authentication (enforced at startup):

```ini
# backend/.env (production — never commit this file)
APP_ENV=production
CARBONLENS_REQUIRE_AUTH=true
CARBONLENS_COOKIE_SECURE=true
CORS_ORIGINS=https://your-frontend-origin
```

Sessions are HttpOnly-cookie based (PBKDF2 password hashing, hashed session
tokens); every business-scoped route checks ownership and returns uniform 404s
for other users' records. See `docs/PHASE_5_SECURITY_REPORT.md` and
`docs/PHASE_5_DEPLOYMENT_DECISION.md`. A prepared single-origin
`Dockerfile` + `docker-compose.yml` is included; local compose keeps a volume
for SQLite/uploads, while production uses PostgreSQL + private object storage.
The image is built and verified locally (Phase 5H); public deployment awaits
operator approval/provisioning.

## Testing

```bat
run-tests.cmd
```

Runs the backend pytest suite plus 20 real Chromium workflows against an
isolated instance (own SQLite/uploads/ports) and a restart-persistence check.
Latest verified baseline (2026-12-12): **115 backend tests** and
**136 full verification checks, 0 failures**.
Reports and screenshots land in `test-artifacts/run-/`.

## Architecture & documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — system and engine design, data flow.
- [docs/SETUP.md](docs/SETUP.md) — installation, OCR/models, production notes.
- [docs/LIVE_DEMO_GUIDE.md](docs/LIVE_DEMO_GUIDE.md) — reproducible demo script.
- Phase reports: `docs/PHASE_1_ENHANCEMENT_REPORT.md` …
  `docs/PHASE_5_FINAL_REPORT.md` (audits and verification evidence per phase).

## Known limitations (honest list)

- No textile forecasting model exists — monthly business forecasts return
  `insufficient_data` until a real paired series clears the readiness gate.
- Material/freight Scope 3 factors are unavailable in the reference pack and
  stay blocked; litre-based fuels need verified density (mass entry works).
- Steel forecast/anomaly artifacts are a 2018 single-plant demonstration.
- SQLite assumes a single backend worker; PostgreSQL is the documented
  scale-out path if concurrency demands it.
- Green-finance rules are internal readiness guidance, not lender criteria.

## Repository notes

- `backend/carbonlens.db`, `backend/uploads/`, `.env` files and test artifacts
  are git-ignored and must never be committed. Trained model artifacts
  (`models/*.joblib`, ≈5 MB total) are tracked in git (no LFS needed at this size).
- Original datasets and model artifacts are never modified by the test suite.
