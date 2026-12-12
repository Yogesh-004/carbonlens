# CarbonLens MSME — Phase 3 Report: Carbon Passport, Impact Tracking & Green Finance Intelligence

Date: 11 December 2026. Baseline audit (pre-edit): `docs/PHASE_3_BASELINE_AUDIT.md`.
Baseline tests: 75 passed. No schema migration. No model/dataset changes.
No git/GitHub operations. `models/*` git modifications predate Phase 3.

---

## 1. Baseline audit findings

See `docs/PHASE_3_BASELINE_AUDIT.md`. Headlines: passport generation was form-driven
(no stored-record impact endpoint, no scope/coverage embedding, PDF without page
numbers or scope/coverage sections, unvalidated `activity:`/`document:` references);
implementation statuses lacked in-progress/brief lifecycle labels and estimated-vs-
measured presentation; finance had only the 6-item checklist with no evidence
categories, sources, next steps, or review-required state.

## 2. Existing functionality preserved

- All 75 pre-existing backend tests pass with **zero existing test files modified**
  in Phase 3 (only `tests/test_phase3_impact_finance.py` added).
- Passport core math unchanged (`absolute_change_kwh`, percent, production-normalized
  saving, avoided kg for reductions, `verification_status`, input SHA, document
  hashes, example `data_mode`); Chromium H/I/P and `inspect_test_pdf` assertions pass.
- Finance core 6-item checklist and completeness denominator/semantics unchanged
  (workflow J 100% case passes); disclaimer/completeness wording preserved.
- Implementation route semantics unchanged (one row per business+plan, history
  appended, simulated/example guards); stored statuses remain valid.
- Phase 1/2 behavior (recommendations, CO2 labels, intensity/readiness, steel artifacts) untouched.

## 3. Files modified

| File | Why |
|---|---|
| `backend/engines/impact_engine.py` (new) | Stored-record period snapshots + baseline-vs-actual comparison + lifecycle mapping. Read-only; recomputes both periods with the same `carbon_engine` methodology. |
| `backend/engines/passport_engine.py` | Signed emissions change/direction (increases no longer clamped away), measurement classification; professional 11-section PDF with page numbers. |
| `backend/routes/passport.py` | Record enrichment (business profile, carbon accounting/coverage, energy-production, finance summary, evidence provenance) + cross-business reference rejection (422). |
| `backend/engines/finance_engine.py` | Additive evidence categories A–E with statuses/sources/next steps, review-required list, rules basis. |
| `backend/routes/journey.py` | `GET /investment-tracking` unified lifecycle; `lifecycle_status` on implementations list. |
| `backend/routes/workflow.py` | `GET /businesses/{id}/impact` (pattern-validated periods, ownership-checked implementation). |
| `backend/models/schemas.py` | Additive `implementation_in_progress` status literal. |
| `frontend/src/api.js` | `impact`, `investmentTracking` clients. |
| `frontend/src/pages/Passport.jsx` | Scope/coverage sections, absolute emissions change stat, stored-record availability lines. |
| `frontend/src/pages/Implementation.jsx` | Lifecycle badges/costs, investment-tracking list (expected vs measured), baseline-vs-actual impact panel; new status option. |
| `frontend/src/pages/Finance.jsx` | Evidence-category rendering with status badges, sources, next steps, review-required line. |
| `tests/test_phase3_impact_finance.py` (new) | 17 regression tests. |
| `docs/PHASE_3_BASELINE_AUDIT.md`, this report | Audit + final report. |

## 4. API changes

Additive only:
- `GET /api/businesses/{id}/impact?baseline_period=&current_period=&implementation_id=` — 404 unknown business/implementation-of-another-business; 422 malformed periods.
- `GET /api/businesses/{id}/investment-tracking` — unified lifecycle items.
- `Passport` generate response gains `business_profile`, `carbon_accounting`, `energy_production`, `finance_readiness_summary`, `evidence_provenance`, `classification`, `emissions.signed_change_kg_co2/absolute_reduction_kg/direction`; factors now resolved even without a reduction. Cross-business `activity:`/`document:` refs → 422 `cross_business_reference`.
- `GET /implementations` items gain `lifecycle_status`. Finance check gains `evidence_categories`, `review_required_documents`, `next_steps`, `rules_basis`, `not_loan_probability`. Implementation POST accepts `implementation_in_progress`.

## 5. Database changes and migration safety

**None.** No tables/columns added; no migration required or performed. Impact
comparison is computed on read from existing `Activity`/`Emission`-equivalent
calculations, `Production`, `Document`, `Implementation`, `InvestmentPlan`,
`Recommendation`, `Passport` rows. Passport/assessment payloads remain JSON in
existing tables; historical passport records are never rewritten (asserted by test).

## 6. Carbon Passport enhancements

Generated records now embed, where a business is linked:
- **Business profile**: name, sector, manufacturing process, location, production unit, registration-recorded flag (number itself not copied).
- **Carbon accounting**: scope-wise detail with per-scope CO2/CO2e labels (Scope 2 grid = CO2; Scope 1 fuels = CO2e), totals, coverage (calculated/total/blocked), blocked-activity list with reasons — unavailable/blocked items excluded and listed, never zero-filled.
- **Energy & production**: stored-record views for both passport periods (electricity kWh, production + normalized intensity, activity/document IDs) or explicit unavailable reasons; fuel noted as reported separately.
- **Evidence provenance**: each `activity:`/`document:` reference ownership-verified and labelled `verified_business_record`; free-text refs labelled `user_supplied_unverified`. Document hashes, factor ID/source/URL, formula, calculation version/timestamp and input SHA retained.
- **Classification**: `independently_verified: false`, avoided emissions labelled `calculated_estimate_from_supplied_quantities`; limitations prepend the stored-inventory coverage line. The document is never called certified/verified/compliant.

## 7. Impact tracking calculations

`impact_engine.compare` snapshots each period from confirmed stored activities:
electricity (converted to kWh), fuel quantities as recorded, production normalized
(kg/tonne/litre/unit), emissions recomputed per activity with period factors
(scope totals + labels, factor IDs, formulas, blocked list). Comparison:
- `absolute_reduction_kg = baseline − current`; `percent = absolute/baseline×100` (null on zero baseline with reason); signed honestly — increases report `direction: increase` with negative reduction.
- Intensity reduction and production-normalized saving computed **separately**, only when both productions are positive and normalize to the same unit (kg↔tonne comparable; kg↔litre incomparable with reason).
- Status `comparable | partial | incomparable`: a reduction is claimed only when both periods are energy-complete with no blocked activities; missing/mismatched periods yield coded reasons and nulls.
- Verified examples: 2000→1000 kWh, 400→500 kg ⇒ −675 kg CO2 (−50%), intensity 5.0→2.0 kWh/kg (−60%), normalized saving 1500 kWh. Reversed periods ⇒ +675 kg increase, −100%.

## 8. Investment implementation tracking

Unified lifecycle (`lifecycle_status`): `recommended` (unselected recommendation) →
`selected` (selected recommendation / plan project / planned implementation) →
`financing_preparation` → `approved_by_business` → `implementation_in_progress` →
`implemented` → `impact_unavailable` (awaiting evidence) → `impact_measured`
(evidence_available **and** a linked passport exists). Each item carries
recommendation/plan/implementation IDs, estimated capex/annual savings/carbon,
actual cost (null when unrecorded), implementation date, evidence references, and
measured period saving from the linked passport labelled
`calculated_from_matched_records_not_independently_verified`. Selected ≠ approved ≠
implemented is enforced by the mapping and tested. Original plan payloads and
implementation history are preserved (append-only history already existed).

## 9. Finance readiness changes

Core 6-item checklist and completeness % are byte-preserved. Additive
`evidence_categories` (A Business, B Financial, C Energy, D Environmental,
E Operational) with 14 items, each `available|missing|incomplete|requiring_review`
plus source (e.g. `confirmed_activity_records:N`, `investment_plan:{id}`,
`paired_periods:N`, `not_stored_in_carbonlens`) and a concrete next step.
Self-reported checkboxes without a stored record are `requiring_review`, never
upgraded. `review_required_documents` and aggregated `next_steps` are returned;
`rules_basis` labels the guidance internal (no bank-specific rules invented);
`not_loan_probability: true` and existing disclaimers retained. Financial statements
honestly remain `missing` (not stored in CarbonLens).

## 10. PDF improvements

Rebuilt platypus layout: cover + profile, methodology/reporting period, executive
summary, energy, scope-wise emissions (with coverage rows), intensity/production,
baseline-vs-actual impact (signed), implemented investments, evidence & provenance,
coverage & limitations, finance readiness summary. Page-number footer on every page,
generation date, Passport ID, repeat-header tables, wrapped paragraphs (long business
names verified), escaped user text, `Not available` instead of invented zeros, and the
title "CarbonLens MSME - Carbon & Sustainability Performance Passport" — explicitly
*not* a certificate. No internal paths included. Verified extractable strings match
backend values (baseline/avoided 2dp, factor URL, verification status).

## 11. Frontend enhancements

- **Passport**: absolute emissions change stat with direction, scope-by-scope list with correct CO2/CO2e labels, coverage line, stored-record availability for both periods. Existing form labels, `passport-evidence`, limitations and Download PDF preserved.
- **Implementation/Impact**: lifecycle badges and actual-cost on records, tracking list distinguishing expected vs measured (measured labelled calculated/not verified; unavailable never zero), and a stored-record impact panel (period selects from confirmed energy periods, status/direction/absolute+percent/intensity results, reason notes).
- **Finance**: category sections with status badges, source labels, per-item next steps, review-required line; existing checklist form/stats/schemes/export untouched.

## 12. Tests before and after

- Before: **75 passed**. After: **92 passed** (75 unchanged + 17 new in
  `tests/test_phase3_impact_finance.py`): scope labels/coverage/traceability,
  cross-business reference 422, unavailable stored periods, signed increase,
  zero-baseline percent null, PDF validity/large-report/page numbers;
  valid comparison, negative reduction, mismatched/missing periods, unit
  normalization vs dimension mismatch, endpoint validation/ownership;
  lifecycle selected→approved→in-progress, missing costs, implemented→
  impact-measured linkage with estimated-vs-measured, recommendation lifecycle +
  historical passport preservation; finance categories/statuses, evidence-from-
  records, review-required, no-probability claims; restart persistence
  (passport + PDF + impact on a fresh file DB).

## 13. Actual verification results

- `pytest tests -q -p no:cacheprovider`: **92 passed**.
- `run-tests.cmd`: **113 PASS / 0 FAIL / 0 BLOCKED** (92 pytest + 20 Chromium
  workflows + restart check). Report:
  `test-artifacts/run-/20261211-120133-2d4aef/report.md`.
- `npm run build`: **passed** (656 modules; pre-existing chunk advisory only).
- PDF spot-check (engine-level): %PDF header, 3 pages for long-name/long-limitation
  input, `Page 1..N`, all `inspect_test_pdf` strings present.

## 14. Screenshots of the completed workflow

From `test-artifacts/run-/20261211-120133-2d4aef/screenshots/`:
`H_passport.png`, `I_pdf_download.png` (+ `passport.pdf`/`passport.json` in the run
folder), `J_green_finance.png`, `P_implementation_passport_finance.png`,
`O_recommendation_investment_transfer.png`, `K_responsive_layout.png`,
`mobile-dashboard.png`.

## 15. Remaining limitations

- Passport form quantities remain user-supplied unless linked via implementation
  prefill; enrichment labels this honestly (`user_supplied_unverified` vs verified refs).
- Impact comparison is period-vs-period (single months as stored); multi-month
  aggregation windows are not yet exposed (Phase 2 yearly intensity exists separately).
- Fuel *consumption* is reported as recorded; fuel emissions use existing factors
  where available (litre-based fuel still blocked by missing density, by design).
- `impact_measured` requires a linked passport; evidence references alone (without a
  passport) stay `impact_unavailable` — deliberate conservatism.
- Financial statements/quotations are not stored in CarbonLens; finance items depending
  on them remain missing/requiring-review with next steps.
- No authentication: business isolation is by-ID ownership checks on references/
  implementations, not multi-tenant security. The :8000 dev backend still serves
  pre-Phase-3 code until restarted (isolated verification exercised the new code).

## 16. Recommended Phase 4 priorities

1. Multi-period (quarterly/yearly) impact windows reusing `impact_engine` snapshots,
   with M&V-style baseline adjustment notes (operating hours/product mix caveats).
2. First-class evidence attachments for quotations/financial statements (content-
   hashed, stored-path-safe) to promote finance items from requiring-review.
3. Passport from any stored reporting window (not only two periods) with downloadable
   machine-readable (JSON) export alongside PDF.
4. Authenticated business accounts before any multi-user sharing of passports.
5. Lender/scheme rule packs only from authoritative published sources, versioned.
