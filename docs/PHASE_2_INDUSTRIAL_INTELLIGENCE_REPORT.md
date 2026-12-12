# CarbonLens MSME — Phase 2 Report: Industrial Intelligence & Forecasting Enhancement

Date: 11 December 2026. Baseline audit (written before any Phase 2 edit):
`docs/PHASE_2_BASELINE_AUDIT.md`. Phase 1 baseline: 59 backend tests, 80 verification
checks. No steel model was retrained; no model artifact was rewritten by Phase 2
(the `models/*` modifications in git status predate Phase 2). No textile model exists
or was trained. No database migration was added. No git/GitHub operations performed.

---

## 1. Initial implementation audit

See `docs/PHASE_2_BASELINE_AUDIT.md` for the full file map and evidence. Key findings:

- Forecasting/anomaly artifacts are steel-only held-out replay/evaluation products of
  `train_models.py` (UCI 851, chronological 70/15/15, HistGradientBoosting selected by
  validation MAE, IsolationForest on scaled train features). Inference rebuilds features
  through the shared `train_models.build_features` and selects by stored `feature_names`.
- `business_context.energy()` computed a legacy `intensity` only for energy periods with
  same-period production; production-only periods were invisible, no reasons, no unit
  normalization, no yearly aggregation, no own-baseline, no coverage summary.
- Anomaly explanations were one generic sentence; no severity bands, deviation context,
  hypotheses, investigation steps, or minimum-data gate.
- Forecast payload lacked explicit replay/type/horizon/metrics-language/feature-consistency
  presentation metadata.
- No textile data-readiness workflow existed. `train_baseline` read only
  `Production.electricity_kwh`, which the UI never sets — so the real UI flow could never
  train the business baseline even with complete records.
- Benchmark payloads lacked explicit external-vs-own, regulatory-limit, comparability fields.
- Frontend had no intensity/readiness panel and generic anomaly detail.

## 2. Existing functionality preserved

- All 59 pre-existing backend tests pass unchanged (no test deleted/skipped/weakened;
  no existing test file needed editing in Phase 2).
- Steel `forecast_series`/`anomaly_series` **points arrays are byte-identical in shape**
  (same keys/values; asserted by test and by Chromium workflow D's deep equality against
  artifact references). Flagged total (13,442 / 34,944) unchanged.
- Legacy `/api/businesses/{id}/energy` keys preserved: `periods[].intensity`,
  `latest`/`previous`, `comparison`, `forecast.available=false` (+ additive `status`),
  benchmark hook. Phase 1 recommendation/carbon behavior untouched and regression-tested.
- Benchmark unavailable message unchanged (asserted verbatim by workflow E).
- Production POST remains an upsert; example-workspace training prohibition unchanged.

## 3. Files modified and why

| File | Change |
|---|---|
| `docs/PHASE_2_BASELINE_AUDIT.md` (new) | Pre-modification baseline audit. |
| `backend/engines/industrial_engine.py` | Forecast replay metadata + feature-consistency check; structured anomaly explanations + severity bands + minimum-data gate; benchmark applicability fields; **new** `normalize_production_quantity`, `energy_intensity` (monthly/yearly), `own_baseline`, `data_readiness`; `train_baseline` now resolves energy from confirmed activities for the same period and normalizes quantity (same Ridge math/gate). |
| `backend/engines/business_context.py` | `energy()` gains `data_coverage`, `own_baseline`, per-period intensity unit/basis/reason, production record refs; document lookups prefetched (no per-activity query). Legacy keys unchanged. |
| `backend/routes/workflow.py` | New `GET /api/businesses/{id}/energy-intensity` (monthly/yearly, Literal-validated) and `GET /api/businesses/{id}/data-readiness`. |
| `tools/infer_steel.py` | Additive severity band + score interpretation in steel inference output. Same shared feature builder; no refit. |
| `frontend/src/api.js` | `energyIntensity`, `dataReadiness` clients. |
| `frontend/src/components/BusinessEnergy.jsx` | Data-coverage + own-baseline stats, unmatched-period note. Existing stat labels/form preserved. |
| `frontend/src/pages/Industrial.jsx` | Forecast replay explanation + MAE/RMSE language + feature status; anomaly What/How/Evidence/Hypotheses/Investigate detail + severity/deviation% columns; new Business energy intensity & data readiness panel; benchmark external-reference applicability note; baseline readiness line. Existing panel titles preserved. |
| `tests/test_phase2_industrial.py` (new) | 16 regression tests (see §10). |
| `docs/PHASE_2_INDUSTRIAL_INTELLIGENCE_REPORT.md` (new) | This report. |

## 4. Energy-intensity implementation and numerical test examples

Deterministic, electricity-only: `intensity = confirmed grid electricity (kWh, converted) / same-period Production quantity (normalized)`. Fuel is never converted or mixed (`fuel_energy_included=false`; fuel periods listed separately). Results are labelled `derived` with `measurement_type`, source activity IDs and production record ID. Production mass normalizes to kg (tonne/mt at 1000 kg), volume to litre, count to unit; other dimensions are `invalid_production_unit`. Periods match only within the same `YYYY-MM`. Unavailable stays `null` with coded reasons (`production_missing`, `production_zero`, `production_invalid`, `energy_missing`, `energy_unit_invalid`, `invalid_production_unit`, `duplicate_production_records`).

Verified examples (tests):
- 1000 kWh / 400 kg (2025-04) = **2.5 kWh/kg**.
- 2000 kWh / 2 tonne → normalized 2000 kg = **1.0 kWh/kg**.
- Yearly 2025: (1000+2000) kWh / (400+600) kg = **3.0 kWh/kg**, with energy-only 2025-06 listed incomplete; a same-period 100 kg diesel activity does not change the value.
- Zero production (direct DB fixture) → `null` + `production_zero`; missing production → `null` + `production_missing`; mismatched periods remain two incomplete entries.
- Own baseline: median of monthly intensities (2.5, 3.0, 2.0 → **2.5 kWh/kg**), available only with ≥3 paired periods in one normalized unit; explicitly *not* an external benchmark.

## 5. Anomaly detection improvements

Saved IsolationForest output preserved verbatim in `points`; enrichment is additive on
`top_anomalies`: reporting period, `deviation_kwh`, `deviation_percent_vs_expected`,
`severity_band` with documented presentation thresholds (≤−0.62 high, ≤−0.55 elevated,
else flagged — bands order investigation priority, they are not fault severities),
`score_interpretation` ("negative decision value… not probabilities"), `what_happened`,
`how_unusual`, `evidence_summary` (flagged/total artifact context), hypotheses explicitly
prefixed `HYPOTHESIS (unverified)`, and concrete `investigation_steps`. No precision/
recall/accuracy is claimed (`accuracy_note`). Minimum-data gate:
`MIN_ANOMALY_RECORDS = 1000`; missing/short artifact → `status: insufficient_data` with
empty lists (tested). Steel inference output gained the same band/interpretation.

## 6. Forecasting changes and model limitations

- Payload now states `forecast_type: held_out_test_replay` with explanation that points
  are historical steel test-period evaluation (−2018-11-07→2018-12-31), *not* a business
  or future forecast; `training_industry: steel`; `prediction_horizon` one 15-minute
  interval ahead; plain-language MAE/RMSE/R² interpretations; known limitations carried
  from model metadata.
- Feature consistency is computed and exposed: `preprocessing_config.json` features vs
  `model_metadata.json` forecast features — currently **verified** (17 features, same
  order), with inference method/leakage controls described. A mismatch is detectable
  (tested by tampering the config path). Inference already shared
  `train_models.build_features` + stored `feature_names`; unchanged.
- Metrics (unchanged artifacts): test-selected-refit MAE 3.985402, RMSE 8.096872,
  R² 0.932583 on 5,242 held-out steel intervals; naive-persistence MAE 5.055679.
- Business monthly forecasting remains explicitly `insufficient_data`
  (`energy().forecast`, readiness `business_forecast`) — the steel model is never applied
  to textile/monthly business records. No genuine future forecast was claimed; presentation only.

## 7. Textile data-readiness status

New `GET /api/businesses/{id}/data-readiness` (textile processes recognized:
knitting/dyeing/weaving/spinning/printing/garmenting/compacting/embroidery, plus textile
sector): coverage (energy/production/union/paired periods, energy-only and production-only
lists, missing months inside the observed span, paired fraction, operating-hours-recorded
count, explicit "no persisted operating-days source"), own baseline, incomplete-reason
codes, `next_required_data` sentences, and a 12-paired-period project gate
(`MIN_BASELINE_RECORDS`, pre-existing). Sufficient → `training_plan.status:
ready_to_propose` with a documented plan (freeze dataset, chronological split, held-out
MAE/RMSE/R², never replace steel artifacts); otherwise `insufficient_data` with the gap
stated. Nothing is trained by the readiness call. Example workspaces remain prohibited.
`train_baseline` (separate explicit button) now also accepts confirmed-activity energy
for the same period and verified unit equivalents, so a fully paired real business can
train; verified by test (12 paired months → `trained`; artifact cleaned up by the test).

## 8. Benchmarking changes and sources

Additive fields only; values/messages unchanged:
- Sector references (Tiruppur cluster profile 2010-11, Table 2.11; knitting 0.26,
  dyeing 0.71, compacting 0.05, embroidery 0.12 kWh/kg) now carry
  `benchmark_type: external_published_reference`, `is_regulatory_limit: false`, and an
  applicability note (same process only; check product mix/boundary/period).
- Dyeing distribution (MDPI 2022 Table 1, Bangladesh 2019 annual factories) gains
  `source_url`, `reference_period`, `geography`, and the same external/not-regulatory flags;
  comparison gains `comparison_basis`, `comparable: true`, applicability text.
- Top level distinguishes the single-period user-supplied factory SEC
  (`factory.value_kind`) from an own historical baseline
  (`own_historical_baseline.available=false` here, pointing to the intensity/readiness
  endpoints). No cross-process comparison was added; unavailable processes keep the
  existing message.

## 9. API and database changes

- **New (additive):** `GET /api/businesses/{id}/energy-intensity?granularity=monthly|yearly`;
  `GET /api/businesses/{id}/data-readiness`. Both 404 for unknown businesses; invalid
  granularity → 422.
- **Additive enrichment:** `/api/analytics/forecast`, `/api/analytics/anomalies`
  (points unchanged), `/api/analytics/benchmark`, `/api/businesses/{id}/energy`,
  `/api/analytics/steel-inference`.
- **Database:** no schema change, no migration. Reuses `Activity`, `Production`,
  `Business`, `ExampleWorkspace`. `energy()` document lookups are batched (one query);
  intensity/readiness use grouped queries (no per-period document fetches).

## 10. Tests before and after

- Before: **59 passed** (`pytest tests -q -p no:cacheprovider`).
- After: **75 passed** — 59 original unchanged + 16 new in
  `tests/test_phase2_industrial.py`: valid intensity + tonne normalization; missing/
  mismatched periods explained (not zero); zero production; invalid energy/production
  units (direct DB); duplicate production POST upsert; yearly aggregation + fuel
  exclusion; endpoint 404/422 validation; file-DB restart persistence; anomaly structure/
  honesty + point-shape preservation; anomaly insufficient-data gate; forecast replay
  metadata + feature consistency (+tamper mismatch); business forecast insufficient;
  readiness insufficient/gaps/missing-month; readiness sufficient → plan + baseline
  trained on paired activity records; benchmark applicability/labelling; own-baseline
  distinction.
- Full workflow `run-tests.cmd`: **96 PASS / 0 FAIL / 0 BLOCKED** (75 pytest + 20
  Chromium workflows A–P/K/Z + restart check). Report:
  `test-artifacts/run-/20261211-112650-28d518/report.md`.

## 11. Frontend build results

`npm run build` (frontend/): **passed** (656 modules; only the pre-existing chunk-size
advisory). New/changed UI states: readiness loading text, select-a-business empty state,
insufficient-data wording distinct from zero (`Insufficient data`, `Unavailable`, `—`),
unmatched-period warnings, anomaly detail expansion. Existing components/design system reused.

## 12. Screenshots / evidence of completed UI workflows

From the passing isolated run `test-artifacts/run-/20261211-112650-28d518/screenshots/`:
`D_industrial_intelligence.png` (steel panels with new forecast/anomaly detail),
`E_textile_benchmark.png`, `N_business_energy_and_real_inference.png` (coverage/own-baseline
stats + matched production → 4.5 kWh/kg), `K_responsive_layout.png`,
`mobile-dashboard.png`. Workflow D still deep-equals API points against artifacts.

## 13. Known limitations and deferred tasks

- No textile forecast/anomaly model exists; monthly business forecasting remains
  `insufficient_data` until a documented real paired series and an approved
  training/validation plan exist.
- No persisted operating-days field exists (Production stores period operating hours as
  recorded); readiness reports this explicitly rather than inventing days.
- Anomaly severity bands are presentation thresholds on an unlabelled artifact score —
  not calibrated fault probabilities; no accuracy metrics claimed.
- Yearly aggregation requires calculated months in one normalized unit; mixed-unit years
  are reported incomplete.
- Steel artifacts/reporting remain a 2018 single-plant demonstration; the running dev
  backend on :8000 still serves pre-Phase-2 code until restarted (isolated verification
  already exercised the new code).

## 14. Recommended Phase 3 work

1. Collect consented real textile monthly series (energy + production + operating
   days/hours + process) into the readiness gate; only then propose/train a textile
   baseline with chronological validation and its own model card.
2. Add labelled anomaly outcomes (business-confirmed investigation results) before any
   precision/recall reporting; consider production-normalized deviation views.
3. Persist operating-days on Production (additive migration) and per-process production
   splits where a business runs multiple processes.
4. Refresh sector benchmarks with dated Indian sources and uncertainty ranges.
5. Business-side short-term forecasting only after (1), with horizon-specific validation.
