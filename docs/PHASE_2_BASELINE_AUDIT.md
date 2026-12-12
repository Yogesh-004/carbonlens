# Phase 2 Baseline Audit (pre-modification)

Date: 11 December 2026. Written before any Phase 2 code change, per brief §0/§10.
Baseline test state at audit time: **59 backend tests passed**
(`pytest tests -q -p no:cacheprovider`), Phase 1 report at
`docs/PHASE_1_ENHANCEMENT_REPORT.md`. Working tree already contained Phase 1 and
earlier uncommitted changes; nothing was cleaned up or reverted.

## File map (exact responsibilities)

| Concern | Files |
|---|---|
| Forecasting (steel) | `train_models.py` (training, feature build, artifacts), `models/energy_forecast.joblib`, `models/forecast_series.json`, `models/model_metadata.json`, `models/evaluation_metrics.json`, `models/preprocessing_config.json`, `tools/infer_steel.py` (subprocess inference reusing `train_models.build_features`), `backend/engines/industrial_engine.forecast_series`, `GET /api/analytics/forecast`, `GET /api/analytics/steel-inference` |
| Anomaly detection (steel) | `train_models.py` (IsolationForest fit on scaled train features), `models/anomaly_detector.joblib`, `models/anomaly_series.json`, `backend/engines/industrial_engine.anomaly_series` (adds generic reason/investigation text), `GET /api/analytics/anomalies` |
| Industrial benchmarks | `data/data/reference/sector_benchmarks.csv` (knitting/dyeing/compacting/embroidery, Tiruppur 2010-11), `data/data/real_reference/textile_dyeing_2019.csv` (MDPI 2022 Table 1, Bangladesh dyeing), `backend/engines/industrial_engine.benchmark`, `GET /api/analytics/benchmark`, `GET /api/analytics/textile-reference` |
| Business production records | `backend/models/database_models.Production` (unique business+period, quantity/unit/operating_hours/electricity_kwh), `backend/routes/production.py` (upsert POST + list GET), `backend/models/schemas.ProductionCreate/Read` |
| Energy consumption history | `backend/models/database_models.Activity` (confirmed grid_electricity etc.), `backend/engines/business_context.energy()` (period alignment, legacy `intensity`, comparison, benchmark hook, steel-forecast-unavailable message), `GET /api/businesses/{id}/energy` |
| Industrial API routes | `backend/routes/analytics.py` (model-status, forecast, anomalies, benchmark, textile-reference, datasets, baseline, steel-inference) |
| Frontend | `frontend/src/pages/Industrial.jsx` (steel demo panels, benchmark form, baseline button), `frontend/src/components/BusinessEnergy.jsx` (business energy stats, matched-production form, steel inference panel), `frontend/src/api.js` (analytics/production/energy clients) |

## Verified pre-existing behavior (evidence)

- Steel forecast artifact: held-out test replay only. `forecast_series.json` points are
  test-period actual vs one-step-ahead predicted (2018-11-07→2018-12-31, 5,242 test
  records, chart stores last 288). Metrics (selected refit): MAE 3.985402, RMSE 8.096872,
  R² 0.932583 (`evaluation_metrics.json`, independently recomputed in the Dec audit).
- Features (17): lags 1/2/4/96, shifted rolling mean/std, reactive lags, hour/minute/
  day-of-week/is_weekend/nsm, lagged load dummies. Leakage controls documented in
  `preprocessing_config.json`; inference rebuilds features via the same
  `train_models.build_features` and selects columns by the artifact's stored
  `feature_names` order (`tools/infer_steel.py:9-17`). Chronological 70/15/15 split.
- Anomaly artifact: IsolationForest (contamination=auto) on train-scaled features;
  13,442 / 34,944 flagged (38.47%) across all splits; `top_anomalies` = 50 lowest scores.
  Scores are negative decision values, not probabilities. No labelled ground truth.
- `business_context.energy()`: sums confirmed grid-electricity activities per period
  (converted to kWh), attaches same-period `Production` (quantity/unit) and computes
  legacy `intensity = kWh / production_quantity` when quantity > 0, else `None`.
  Production-only periods are silently dropped; energy-only periods get
  `intensity: None` with no reason. No unit normalization of production (kg assumed by
  benchmark hook: only `production_unit == 'kg'` triggers benchmarking). Fuel activities
  are not included in energy totals. DB lookups are per-activity (`db.get(Document)`)
  — acceptable at demo scale.
- `Production` POST is an upsert by (business, period): a repeated POST overwrites the
  same row (no duplicate rows possible; the DB has a unique constraint). The frontend
  never sets `Production.electricity_kwh` or `operating_hours`, so
  `industrial_engine.train_baseline` (which reads only `Production.electricity_kwh`)
  always returns `insufficient_data` through the UI flow today.
- Benchmarks: process-matched only (no cross-process comparison). Dyeing distribution
  source/period already recorded in payload. Knitting etc. references carry
  `reference_period`, `geography`, `verification_status`, `source_url/table`, notes.
  No explicit `is_regulatory_limit` / applicability fields yet.
- Frontend Industrial page: steel panels hidden behind `<details>`; BusinessEnergy shows
  previous/latest/change/expenditure/intensity stats with text fallbacks (not zeros);
  benchmark form + baseline button present. No per-business anomaly interpretation,
  no intensity series chart, no data-readiness panel.
- Existing test coverage: 59 pytest (incl. energy/intensity assertions in
  `test_integration_journey.py:40-41`, baseline-prohibited-for-example at :93-96);
  20 Chromium workflows incl. `D_industrial_intelligence` (asserts forecast/anomaly
  `points` deep-equal the artifact slices — **point objects must not change shape**),
  `E_textile_benchmark`, `M_guided_example_tinyllama`, `N_business_energy_and_real_inference`.

## Gaps Phase 2 must close (no behavior above may break)

1. No first-class, explained energy-intensity series (monthly/yearly), no reasons for
   missing/mismatched/invalid periods, production-only periods invisible.
2. Anomaly explanations are generic one-liners; no severity scale, deviation magnitude
   context, historical support, or structured investigation steps. No minimum-data gate
   on the business side (steel artifact always served as-is).
3. Forecast payload lacks explicit presentation metadata for the UI (type =
   held-out replay, horizon, MAE/RMSE plain-language, feature-consistency status);
   panel title "Held-out forecast" is correct but must be unmistakable.
4. No textile data-readiness workflow/report; baseline training gate disconnected from
   confirmed activity energy.
5. Benchmark payload lacks applicability/regulatory-limit/comparability fields.
6. No tests for intensity edge cases (zero/missing/mismatched/invalid/duplicate/aggregation),
   anomaly explanation, forecast feature consistency, readiness, benchmark applicability.

## Preservation constraints adopted for Phase 2

- No retraining; no model artifact writes. `points` arrays and flagged totals unchanged.
- New API surface additive; legacy `energy()` keys preserved (`intensity`, `latest`,
  `comparison`, `forecast.available=false`, benchmark hook).
- No DB schema changes planned (reuse `Production`/`Activity`/`Business`/`Equipment`).
- `train_baseline` training math unchanged; only its data-readiness reporting may be
  supplemented additively, and any use of activity-derived energy must be explicit.
