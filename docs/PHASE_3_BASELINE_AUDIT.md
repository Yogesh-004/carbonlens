# Phase 3 Baseline Audit (pre-modification)

Date: 11 December 2026. Written before any Phase 3 code change.
Baseline (this session): **75 backend tests passed**; Phase 2 full verification
96 PASS / 0 FAIL (`docs/PHASE_2_INDUSTRIAL_INTELLIGENCE_REPORT.md`). Phase 1/2
reports read. Uncommitted Phase 1+2 changes present in the working tree; nothing
reverted. No DB migration in Phase 2; none planned for Phase 3 unless documented.

## File map

| Concern | Files |
|---|---|
| Passport generation | `backend/engines/passport_engine.generate` (before/after from supplied quantities; grid-only avoided emissions; verification_status; input SHA-256), `backend/routes/passport.py` (generate/get/pdf, `/api/reports/{id}` alias, implementation-prefill delegation, document hashes), `backend/models/schemas.PassportRequest` (period pattern, non-negative energies) |
| PDF | `passport_engine.build_pdf` (ReportLab Platypus, A4, 2-col tables, no page numbers/footer, title "Carbon Reduction Proof Passport") |
| Impact tracking | None as a first-class stored-record comparison. Nearest: `journey.prefill` (implementation-linked baseline/current electricity+production from `business_context.energy`, raw-unit equality only), passport `production_normalized_saving_kwh`, `carbon_engine.emissions_summary` (per-period stored emissions, scope labels, blocked list) |
| Investment implementation | `Implementation` table (plan_id unique per business via route lookup, status, payload JSON with history), `ImplementationRequest` (statuses: planned/financing_preparation/approved_by_business/implemented/awaiting_performance_evidence/evidence_available; date+confirmation required for implemented+; evidence refs required for evidence_available), `journey.save_implementation` (plan must be optimal+selected; simulated only for example workspaces), `business_context.projects/recommendations` (selected/stale logic) |
| Finance readiness | `backend/engines/finance_engine.check` (6-item checklist, equally weighted completeness %; DB-derived flags for registration/profile/energy/project/savings; schemes from `data/data/reference/finance_schemes.json`), `routes/finance.py` (+assessment persistence), `journey.finance_context` |
| Frontend | `frontend/src/pages/Passport.jsx` (manual form, recorded-periods loader, implementation-evidence loader, result stats, PDF download), `Finance.jsx` (6-checkbox form, schemes), `Implementation.jsx` (plan select, status form, records list) |

## Verified pre-existing behavior / evidence

- `passport_engine.generate`: absolute/percent energy change; production-normalized
  saving only when both productions present; `reduction_kwh = max(baseline-current,0)`
  (increases produce no avoided emissions and no signed delta); avoided kg via CEA grid
  factor for current period, labelled CO2; never independently verified
  (`independently_verified_reduction_kg: None`); `test_hardening` asserts lower-production
  is not efficiency and normalized saving 0 in that case.
- Passport route: implementation-linked generation replaces payload with
  `journey.prefill` (requires implemented+ status, baseline < implementation month ≤
  current, confirmed energy both periods; production only when raw units equal);
  records `data_mode`, `implementation_id`, `document_hashes` for `document:{id}` refs.
  **Gap:** `activity:{id}`/`document:{id}` references are not ownership-validated;
  business profile/emissions-by-scope/coverage are not embedded in the passport record.
- PDF (current): contains business name, passport ID, baseline kWh (2dp), avoided kg
  (2dp), factor source URL, "Not independently verified", title-cased verification
  status — all asserted by `tools/inspect_test_pdf.py` in Chromium workflows H/I/P.
  No page numbers, no scope table, no coverage/exclusions section, no finance summary.
- Finance: core 6 items and completeness semantics are asserted by workflow J
  (100% when all checked; explanation contains "not an approval probability";
  scheme source URLs match the reference file) and `test_workflow` (Equipment
  quotation missing by default). No category breakdown (business/financial/energy/
  environmental/operational), no per-item source/next-step, no review-required state.
- Implementation statuses lack "implementation in progress" and brief labels
  (Recommended/Selected/Impact measured/Impact unavailable are implicit across
  Recommendation.selected, InvestmentPlan.selected, Implementation.status).
  Estimated (plan totals) vs measured (passport normalized saving) exist but are
  not presented together.
- Impact comparison from stored records does not exist as an endpoint: periods must
  be manually transcribed into the passport form (or via prefill with raw-unit equality).
  No signed absolute emissions reduction, no incomparable-period handling, no
  zero-baseline percent handling beyond `None` in the form engine.

## Browser/test constraints that must not break

- H: passport stats (`Energy change` −1,200, −50%), "Not independently verified" in
  panel text, document references in `passport-evidence`, reload persistence.
- I/P: PDF assertions via `inspect_test_pdf` (strings above) for both manual and
  example passports (example: −600 kWh, normalized saving 600, `document_hashes` = 2).
- J: finance completeness semantics and disclaimer wording substrings.
- P: implementation save via UI, passport prefill flow, finance context shows plan.
- `test_integration_journey`: full example → select → plan → implementation →
  prefill → passport → PDF chain; staleness 409s.

## Phase 3 plan (additive only, no schema migration expected)

1. New `impact_engine`: stored-record period snapshots (energy incl. fuel quantities
   reported raw, production normalized, emissions via `carbon_engine.calculate` per
   activity with factor/formula evidence, scope labels, blocked list) and a
   baseline-vs-current comparison (absolute/percent signed, intensity separate,
   zero-baseline-safe percent=null, incomparable reasons). Route
   `GET /api/businesses/{id}/impact`.
2. Passport record enrichment in the route (business profile, scope-wise carbon
   accounting + coverage/exclusions from `emissions_summary`, energy/production for the
   two periods, finance-readiness summary, measurement classification) + cross-business
   `activity:`/`document:` reference validation (422). Core generate math unchanged.
3. Unified investment lifecycle view (recommended/selected/approved/in-progress/
   implemented/impact measured/impact unavailable) + additive
   `implementation_in_progress` status; lifecycle_status on implementations list.
4. Finance evidence categories A–E with available/missing/incomplete/requiring-review
   statuses, sources and next steps; core 6-item completeness unchanged.
5. Professional multi-section PDF with page numbers, wrapping tables, coverage/
   limitations, no certificate language, no internal paths.
6. Frontend: passport scope/coverage/impact sections, implementation lifecycle +
   impact comparison panel, finance categories/next-steps.
