# Phase 1 Enhancement Report — Correctness, Data Integrity and Recommendation Intelligence

Date: 11 December 2026
Baseline: Master Technical Audit (11 Dec 2026). Scope executed: Phase 1 Tasks 1–6 only.
No authentication, cloud deployment, textile model training, dead-code deletion, or UI
redesign was performed. No GitHub/git operations were performed. Original training CSVs
and model artifacts were not regenerated or modified by this phase (pre-existing
uncommitted changes to `models/*`, `README.md`, `docs/SETUP.md`, `backend/.env.example`
and the untracked `pytest.ini` predate this phase and were left untouched).

---

## 1. Files changed

Backend:

- `backend/models/schemas.py` — explicit operating-hours fields + validation; optional
  confirmed `energy_tariff` on document confirmation.
- `backend/engines/business_context.py` — server-side recommendation input resolution
  with provenance; confirmed-tariff preference in energy context.
- `backend/engines/recommendation_engine.py` — explicit annual-hours resolution;
  provenance attached to estimates.
- `backend/routes/investments.py` — `POST /api/recommendations` wires resolution.
- `backend/routes/workflow.py` — evidence tariff candidates carry category/status/source;
  equipment entries gain additive `id`/`quantity`.
- `backend/routes/documents.py` — intra-confirmation duplicate detection; confirmed
  tariff stored in existing `confirmed_values` JSON.
- `backend/engines/validation_engine.py` — cross-unit duplicate detection via base-unit
  comparison; shared normalized-quantity helper.
- `backend/routes/emissions.py` — `persist=false` previews now run validation.
- `backend/engines/units.py` — `mt` corrected to metric tonne (1,000 kg); metric-tonne aliases.
- `backend/engines/carbon_engine.py` — bare `"gas"` alias removed; per-scope CO2/CO2e
  labels; CO2-only formula text; additive `emissions_label` on results.
- `backend/engines/data_registry.py` + `backend/routes/factors.py` — one shared
  factor-availability rule.
- `backend/main.py` — additive `emissions_label`/`emissions_unit` on `/api/overview`.

Frontend:

- `frontend/src/pages/Recommendations.jsx` — explicit annual/day/days fields,
  non-overwriting pre-fill, provenance display.
- `frontend/src/pages/Documents.jsx` — reviewable/confirmed energy-tariff field.
- `frontend/src/pages/Carbon.jsx`, `frontend/src/pages/Overview.jsx` — per-scope labels,
  per-activity labels, correct factor-table header.

Tests:

- `tests/test_phase1_enhancement.py` (new, 16 tests).
- `tests/test_workflow.py`, `tests/test_integration_journey.py` — one-line caller updates
  from legacy `operating_hours` to `annual_operating_hours` (assertions unchanged).

## 2. Exact changes

### Task 1 — Recommendation pre-fill and operating-hours unit fix

- `POST /api/recommendations` now resolves inputs server-side
  (`business_context.resolve_recommendation_inputs`) before calling the engine:
  - **Tariff**: user-supplied (request or `existing_specs`) wins; else the tariff from a
    confirmed document field (`confirmed_values.energy_tariff`, latest confirmed document);
    else an extracted-but-unconfirmed tariff is returned only as a review candidate and is
    **not** applied to savings. Missing tariff stays missing — never zero.
  - **Equipment**: persisted equipment matching the requested `equipment_type` supplies
    `quantity`, and rated power mapped by semantics (`rated_power_kw × 1000 → old_w` for
    lighting; `rated_power_kw → shaft_kw` for motor/pump/fan; `→ before_kw` for
    compressor/pump/fan/motor). Fills only blank user fields; user values are never overwritten.
  - **Operating hours**: new explicit fields `annual_operating_hours` (h/year),
    `operating_hours_per_day` (h/day), `operating_days_per_year` (days/year, ≤365).
    Annual hours = per-day × days only when both are available (request or persisted
    per-day + request days). Per-day alone leaves annual **unavailable** — 8 h/day is
    never treated as 8 h/year and no 365-day assumption is made (there is no persisted
    operating-days record). Precedence: request annual → `existing_specs.annual_hours`
    (explicit annual, retained) → derived per-day × days.
  - The ambiguous legacy `operating_hours` field is now **rejected with HTTP 422** and a
    message naming the explicit replacements. Consistent explicit combinations
    (annual == per-day × days) are accepted; inconsistent ones are rejected.
    Regression proof: 8 h/day × 365 days = 2,920 h/year (test below).

### Task 2 — Field-level provenance

Every resolved input carries `{value, unit, category, source, verification_status,
last_updated, requires_review}` where category ∈ `measured | extracted_unconfirmed |
user_provided | engineering_estimate | unavailable` (no recommendation input is ever
labelled `measured`). Response additions: top-level `input_provenance`,
`effective_inputs`, `prefilled_fields`, plus `estimate.input_provenance` per result so
persisted recommendations keep their provenance. The Recommendations UI renders an
"Input provenance" list; extracted candidates are shown as
"candidate — review required, not applied". Estimates remain
`engineering_estimate_from_user_inputs` and are never shown as measured/verified.

### Task 3 — CO2/CO2e correctness (labels only; no numeric changes)

- CEA Scope 2 grid factors remain CO2-only; Scope 1 fuel factors remain GWP-based CO2e.
- `carbon_engine.label_for_gases`: a total is `CO2` only if every contributing gas row is CO2.
- `emissions_summary` gains additive `by_scope_detail` and `by_scope_labels`
  (e.g. Scope 2 → `CO2`, Scope 1 → `CO2e`), per-row `emissions_label` on
  `by_month`/`by_activity_type`, and the existing per-activity label logic now uses the
  shared helper. The mixed-inventory total keeps the inventory convention label `CO2e`.
- Calculation `formula` text: CO2-only results now read
  "CO2 = sum(kg CO2 x GWP100) = … kg CO2 (… CO2-only factor, GWP=1 …)"; multi-gas results
  keep the CO2e formula. Numeric results are unchanged (grid 1000 kWh = 675 kg in tests).
- `/api/overview` gains `emissions_label` and `emissions_unit` (`t CO2` when every stored
  emission gas is CO2, else `t CO2e`); `emissions_tco2e` is retained for compatibility.
- Frontend: Carbon page scope stats and factor-table header (`kg CO₂` vs `kg CO₂e` per
  activity) and Overview scope list now use per-scope labels instead of the global label.
  Internal field names (`kg_co2e`, `t_co2e`) are retained for API compatibility.

### Task 4 — Duplicate activity and unit safety

- **Duplicate detection** (`validation_engine.py`): candidates are no longer filtered by
  raw stored unit vs normalized incoming unit. Both sides are converted to the
  dimension's base unit (kg/kWh/l/km/unit) before comparison, so 1 MWh ≡ 1000 kWh ≡
  1,000,000 Wh and 1 tonne ≡ 1 mt ≡ 1000 kg are detected as duplicates.
- **Missing invoice number**: with no invoice number, duplicate protection comes from the
  activity-level check above (verified by test). Repeated identical lines inside a single
  confirmation are also rejected (`documents/confirm`), compared after unit conversion.
- **`mt` unit**: corrected from 1e9 kg (megatonne bug) to 1,000 kg (metric tonne);
  `metric_tonne(s)/metric_ton(s)` aliases added. Historical stored activities and
  calculation history are not rewritten.
- **Ambiguous fuel alias**: bare `"gas"` no longer maps to `natural_gas`; it resolves to an
  unknown activity and blocks with `no_factor` instead of guessing a fuel.
- **`persist=false` validation** (`routes/emissions.py`): previews (direct and by
  `activity_id`, the latter excluding itself from duplicate checks) now run
  `validate_activity` and return clear HTTP 422 `validation_failed` responses. A stateless
  preview without `business_id` still works when structurally valid (only
  `business_required` is waived).
- **Factor availability**: registry, factor API and calculations now share
  `data_registry.factor_is_available` (numeric value present and verification status not
  `unavailable`); semantics unchanged.

## 3. API compatibility assessment

Additive/backward-compatible except two deliberate, brief-mandated tightenings:

| Endpoint | Change | Compatibility |
|---|---|---|
| `POST /api/recommendations` | `operating_hours` → 422 with guidance; new optional hour fields; additive response keys (`input_provenance`, `effective_inputs`, `prefilled_fields`, `estimate.input_provenance`) | Breaking only for the ambiguous legacy field (in-repo callers updated). All previous response fields and numbers preserved. |
| `POST /api/documents/confirm` | Optional `energy_tariff` field; duplicate-line rejection | Additive; stricter duplicate rejection is the intended fix. |
| `POST /api/emissions/calculate` (`persist=false`) | Previews validated; invalid/duplicate previews → 422 `validation_failed` | Valid previews unchanged; invalid ones previously slipped through, now clearly rejected. |
| `GET /api/emissions/summary` | Additive `by_scope_detail`, `by_scope_labels`, row labels | Back-compatible. |
| `GET /api/overview` | Additive `emissions_label`, `emissions_unit` | Back-compatible. |
| `GET /api/businesses/{id}/evidence` | Tariff candidates gain `category`, `verification_status`, `source`, `last_updated`; equipment gains `id`, `quantity`. Confirmed-field tariffs report new status `confirmed_document_field`; extracted ones keep `extracted_tariff_requires_review` | Additive. |
| `GET /api/factors` | Same availability values via shared rule | Compatible. |
| Units | `mt` conversion corrected (1e9 → 1000 kg); `"gas"` alias removed | Bug fixes; affected inputs previously produced wrong/guessed results. Historical records untouched. |

## 4. Database / migration impact

None. No tables, columns or migrations were added or altered. The confirmed tariff is
stored inside the existing `documents.confirmed_values` JSON column. Recommendation
provenance is stored inside the existing `recommendations.payload` JSON via the existing
persistence path. Calculation history payloads gain an additive `emissions_label` key on
new calculations only; prior history rows are preserved verbatim (asserted by test).

## 5. Tests added (`tests/test_phase1_enhancement.py`, 16 tests)

1. `test_recommendation_prefill_from_confirmed_records` — confirmed tariff + persisted
   equipment quantity/old_w + 8×365=2920 derived annual hours; provenance categories/sources.
2. `test_user_values_are_never_overwritten_by_prefill` — user quantity/old_w/tariff win.
3. `test_unconfirmed_extracted_tariff_requires_review_and_is_not_applied` — extracted tariff
   is a labelled candidate; kWh estimate computed, INR savings stay `null`.
4. `test_hours_per_day_times_days_equals_annual_hours` — 8 × 365 = 2,920 h/year.
5. `test_legacy_ambiguous_operating_hours_is_rejected` — bare `operating_hours` → 422.
6. `test_hours_per_day_without_days_cannot_derive_annual` — annual unavailable, not zero/guessed.
7. `test_conflicting_explicit_hours_are_rejected` — inconsistent annual vs per-day×days → 422.
8. `test_co2_only_and_mixed_scope_labels` — Scope 2 `CO2`, Scope 1 `CO2e`, mixed total `CO2e`.
9. `test_grid_only_overview_is_labelled_co2` — overview `t CO2`, numeric 0.675 t unchanged.
10. `test_calculation_history_is_preserved` — history rows and values preserved across correction.
11. `test_metric_tonne_conversion_is_1000_kg` — engine + API conversions.
12. `test_bare_gas_alias_is_not_guessed_as_natural_gas` — `gas` blocks `no_factor`; `natural_gas` works.
13. `test_duplicate_activity_with_equivalent_units` — MWh/kWh and mt/kg duplicates → 422.
14. `test_duplicate_without_invoice_number_and_within_one_confirmation` — missing-invoice
    duplicate bill and intra-confirmation duplicate lines rejected; nothing extra stored.
15. `test_factor_availability_uses_one_rule` — shared rule matches registry + API for all factors.
16. `test_persist_false_preview_still_validates` — valid preview 200; bad quantity/unit/period
    and duplicate preview 422; nothing persisted by previews.

## 6. Existing tests before/after

- Before (baseline this session): **43 passed** (`pytest tests -q -p no:cacheprovider`).
- After: **59 passed** (43 original, with two one-line caller updates to the explicit
  annual-hours field, + 16 new). No test was deleted or weakened.
- `run-tests.cmd` (isolated backend + Chromium workflows + restart check):
  **80 PASS / 0 FAIL / 0 BLOCKED** — 59 pytest + 20 Chromium workflows
  (`A`–`P`, `K`, `Z`, incl. `F_recommendations`) + restart check.
  Report: `test-artifacts/run-/20261211-110141-c01867/report.md`.

## 7. Build result

- Frontend production build (`npm run build` in `frontend/`): **passed**
  (656 modules transformed; only the pre-existing chunk-size advisory).
- The already-running dev servers were healthy during verification
  (`127.0.0.1:8000/api/health` → healthy, `127.0.0.1:5173` → 200). Note: the long-running
  backend process on port 8000 still serves pre-change code; restart it to load Phase 1.

## 8. Remaining limitations

- **No persisted operating-days source exists** (equipment stores h/day only), so annual
  hours derived from equipment require the user to supply days/year; until then annual
  hours are honestly `unavailable`. No 365-day default is assumed server-side.
- An extracted tariff is candidate-only server-side. It becomes usable when the user
  confirms it on the document (new tariff field) or accepts it in the Recommendations
  form (then labelled user-provided on submit).
- Equipment `rated_power_kw` mapped to `shaft_kw`/`before_kw` is a review-required
  persisted record, not a measurement; provenance flags `requires_review`.
- The `t` unit alias remains 1000 kg (imperial-ton ambiguity is not distinguished).
- Internal API field names `kg_co2e`/`t_co2e` are retained for compatibility; display
  labels are corrected where they are shown.
- `Production.operating_hours` (per-period hours) semantics were left untouched.
- Gemini extraction remains unexercisable without a `GEMINI_API_KEY` (unchanged).

## 9. Tasks not completed, and why

All six Phase 1 tasks were implemented and verified. One sub-requirement is satisfied by
explicit unavailability rather than derivation: deriving annual hours purely from
persisted records is impossible without inventing operating days, which the brief
forbids — the API therefore requires `operating_days_per_year` (or explicit annual hours)
and reports the missing input instead of guessing.
