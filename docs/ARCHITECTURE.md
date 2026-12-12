# CarbonLens Architecture

## Overview

CarbonLens MSME is a React + FastAPI monolith for Indian manufacturing MSMEs,
organized around five interconnected business engines over one persisted
record set (per business): confirmed activities, production, equipment,
documents, and the artifacts derived from them (recommendations, plans,
implementations, passports, finance assessments).

```
React SPA (Vite) ──HTTPS/JSON──► FastAPI (backend/main.py)
                                   ├─ auth (HttpOnly session cookie)
                                   ├─ routes/*  (thin HTTP layer)
                                   ├─ engines/* (deterministic calculations)
                                   ├─ SQLAlchemy → SQLite (users, businesses,
                                   │   documents, activities, emissions,
                                   │   production, equipment, plans,
                                   │   passports, …)
                                   ├─ uploads/ (owner-scoped, server-named)
                                   └─ models/  (saved steel artifacts)
Document providers: PDF text → OCR → industrial NLU rules
                    → optional TinyLlama (Ollama) / Gemini → user confirmation
```

## Frontend architecture

- `frontend/src/App.jsx` — state-based shell (no router library): sidebar
  navigation (Overview / Measure / Analyze / Improve / Prove / Finance),
  collapsible rail, mobile drawer, business selector, workflow strip driven
  by backend stage state, auth gate when the API reports auth required.
- `frontend/src/api.js` — single `request()` helper (credentialed fetch,
  structured error extraction, `carbonlens:changed` invalidation events).
- `frontend/src/components/ui.jsx` — Panel/Stat/Badge/Field/inputs/DataTable
  plus Phase 4B `Button3D`, `AnimatedNumber`, `StatusPill`, `MetricCard`,
  `SectionHeader`, `ChartPanel`, `PageTransition`.
- Pages mirror engines: Overview, Business, Documents, Carbon, Industrial,
  Recommendations, Optimizer, Implementation, Passport, Finance.
  Non-overview pages are lazy-loaded chunks.

## Backend architecture

- `backend/main.py` — app factory wiring: CORS (allow-list), security
  headers/request-size middleware, global error handler, router inclusion
  behind `get_current_user`, health/overview, optional same-origin static
  serving of `frontend/dist` in production.
- `backend/security.py` — PBKDF2 password hashing, hashed opaque sessions,
  `get_current_user`/`get_optional_user`, and the ownership assertion helpers
  (`assert_business_access`, document/activity/passport variants) returning
  uniform 404s.
- `backend/routes/*` — one router per surface; handlers validate input via
  Pydantic schemas (`backend/models/schemas.py`), assert ownership, then
  delegate to engines. No business logic in routes beyond orchestration.
- `backend/engines/*` — pure/deterministic calculation modules (below).
- `backend/migrations.py` — additive-safe schema evolution (create tables,
  add nullable columns, rebuild only to relax NOT NULL with row copying).
- `backend/seed.py` — idempotent loading of the reference factor pack.

## The five engines

1. **Carbon accounting** (`carbon_engine.py`, `units.py`, `data_registry.py`):
   activity × published factor → per-gas kg with GWP100 → CO2e, except
   CO2-only factors (CEA grid) which stay labelled CO2. Factors are matched
   by Indian financial year; unavailable factors block (never zero/substitute).
   Every calculation stores factor snapshot, formula and timestamp in
   `calculation_history`.
2. **Industrial intelligence** (`industrial_engine.py`, `business_context.energy`):
   period-matched electricity/production intensity (monthly/yearly), own
   baseline (median, ≥3 paired periods), textile data-readiness gate,
   same-process benchmarks, and the saved steel artifacts
   (`train_models.py` build; `tools/infer_steel.py` inference reusing the
   shared feature builder). Business monthly forecasts return
   `insufficient_data` rather than borrowing the steel model.
3. **Investment intelligence** (`recommendation_engine.py`,
   `optimizer_engine.py`): applicability templates that only compute when
   engineering inputs exist; inputs resolve server-side from confirmed
   records with field-level provenance; MILP-style optimizer (SciPy) respects
   budget/eligibility/dependency/exclusion/overlap constraints and rejects
   stale recommendation hashes (409).
4. **Impact tracking** (`impact_engine.py`): baseline-vs-actual comparison
   recomputed from stored records with identical methodology for both
   periods; signed absolute/percent reduction, intensity separately,
   incomparable periods explained instead of claimed.
5. **Passport & finance** (`passport_engine.py`, `finance_engine.py`):
   evidence record (profile, scope-wise emissions, coverage, provenance,
   limitations) + ReportLab PDF; rule-based documentation checklist with
   evidence categories — explicitly not a credit assessment.

## Data flow (happy path)

Upload bill → validate signature/size → store privately → extract
(PDF text/OCR/rules; optional LLM) → **user reviews & confirms** →
activities + emissions calculated & snapshotted → energy/production matched
by period → intensity/readiness computed → recommendations pre-filled from
confirmed records (provenance shown) → optimizer plan → user records
implementation → impact compared from stored records → passport generated
from the same records → finance checklist references the accumulated evidence.

## Security model (Phase 5)

- Auth off by default locally; **required in production** (startup-validated).
- Ownership: every business-scoped handler asserts the caller's user owns the
  business (404 otherwise); new businesses are auto-owned by their creator;
  legacy unowned businesses require an operator claim code.
- Uploads: extension + MIME + signature checks, 10 MB cap, server-generated
  paths, owner-checked downloads. PDFs contain no filesystem paths.
- Sessions: HttpOnly cookies, hashed tokens at rest, expiry, logout revocation,
  per-email/IP rate limiting on auth endpoints.

## Deployment shape (recommended)

Single-origin container (see `docs/PHASE_5_DEPLOYMENT_DECISION.md`):
reverse proxy (TLS) → FastAPI (`--workers 1` for SQLite) serving API +
built frontend; persistent volume for `/data` (database + uploads);
scheduled `tools/backup_db.py` runs; Ollama/TinyLlama, when wanted, runs as a
separate local service and degrades gracefully when absent.
