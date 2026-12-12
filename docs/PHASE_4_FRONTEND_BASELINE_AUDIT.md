# Phase 4 Frontend Baseline Audit (pre-modification)

Date: 11 December 2026. Written before any Phase 4 edit.
Baseline: 92 backend tests passed; full verification 113 PASS / 0 FAIL
(Phase 3 report). Skill applied per user instruction:
**industrial-brutalist-ui** — archetype chosen: **Swiss Industrial Print**
(light matte substrate, carbon ink, hazard-red accent, visible grid rules,
square geometry, mono micro-typography). Reconciliation with the Phase 4 brief:
the brief asks for a premium enterprise SaaS within the existing design system;
the brutalist skin is therefore applied as a token/component theme over the
*existing* React structure/class names (no architecture change), keeping
desaturated semantic status colours for legibility (brief §1) while red is the
structural accent. No gradients/glow/soft shadows; radius → 0.

## Structure inventory

- `frontend/src/main.jsx` — root render + `style.css` import only.
- `frontend/src/App.jsx` — single-page shell (no router library): sidebar nav
  (10 items, 4 groups: Workspace / Carbon / Intelligence / Evidence & finance),
  topbar with business selector (aria-label "Business"), workflow strip derived
  from backend stages, journey prev/next footer, `carbonlens:changed` refresh.
  All 10 pages statically imported (bundle 702 kB JS / 199 kB gzip, mostly recharts).
- `frontend/src/components/ui.jsx` — Panel/Stat/Badge/Field/inputs/Empty/
  ErrorNote/InfoNote/Loading/DataTable/fmt/money. Labels are cloned onto inputs
  (`aria-label` from Field) — Chromium workflows depend on these exact names.
- `frontend/src/components/BusinessEnergy.jsx` — business energy stats + matched
  production form + steel inference.
- Pages: Overview, Business, Documents, Carbon, Industrial (incl. BusinessEnergy),
  Recommendations, Optimizer, Implementation, Passport, Finance.
- `frontend/src/api.js` — `request()` with detail-message extraction + change
  events; all endpoints used by pages exist in the Phase 3 backend inventory.
- `frontend/src/style.css` (317 lines, the only stylesheet) — green forest theme,
  radius 12px, soft shadows, gradient sidebar/coverage bar; responsive
  breakpoints 1000/820/600px; focus-visible, reduced-motion, skip-link present.

## Audit findings

1. **Navigation**: groups do not match the brief taxonomy (Overview/Measure/
   Analyze/Improve/Prove/Finance); active state exists (`aria-current`);
   mobile hides group labels and footnotes; workflow strip duplicates nav
   destinations (acceptable, stage-driven). No dead links found; every button
   checked in workflows performs its action.
2. **Dashboard (Overview)**: real data only, but sections A–F of brief §3 are
   partial — no scope-wise footprint panel (labels exist in summary but rendered
   only inside Inventory coverage), no energy/production/intensity summary
   (energy endpoint not fetched), no passport/finance/impact status.
3. **Documents**: file-picker only (no drag-drop), busy states exist, extraction
   evidence table exists, confirmation flow works; client-side type/size
   pre-validation absent (backend enforces), selected file name not echoed.
4. **Carbon**: scope stats, per-activity factor table/formula, blocked panel —
   strong. No period/scope filters (calculated totals must stay unfiltered).
5. **Industrial**: Phase 2 sections present (BusinessEnergy + steel panels,
   readiness panel, benchmark form). Steel labelling is explicit. No sub-navigation.
6. **Recommendations/Optimizer**: provenance panel (Phase 1), excluded list and
   budget-used stat (Optimizer) present. Tracking lifecycle added Phase 3.
7. **Passport/Finance**: Phase 3 sections present; passport lacks a scope/coverage
   summary derived from the enriched record (added in Phase 3 backend, partially UI).
8. **A11y/perf**: skip-link, focus-visible, reduced-motion, aria labels good.
   Risks: all pages eagerly bundled; repeated `api.workflow` on every mutation
   event (by design); charts use inline hex colours scattered in pages.
9. **Connectivity**: every page calls real endpoints; no hardcoded metrics found.
   Workflow assertions depend on exact stat labels (Total calculated, Test MAE,
   Your SEC, Energy change, Documentation completeness, Latest/Recorded change,
   Energy per production unit, Next 15-minute prediction, Investment) and panel
   titles — **these strings must not change**.

## Phase 4 plan (CSS-first, additive JSX only)

1. `style.css` token overhaul → Swiss Industrial Print (paper/ink/red, square,
   1–2px rules, mono uppercase micro-type, square badges/buttons/inputs,
   print-style tables, halftone-dot body texture, red focus rings).
2. App shell: regroup nav (Overview / Measure / Analyze / Improve / Prove /
   Finance) **without changing item labels**; breadcrumb eyebrow (group / page);
   lazy-load non-overview pages (`React.lazy` + Suspense) for bundle splitting.
3. Overview: add Business overview & coverage, Carbon footprint by scope,
   Energy & production/intensity, Investment & finance status panels fed by
   existing endpoints (supplementary fetches fail soft to "Unavailable").
4. Documents: drag-and-drop zone + client validation echo, preserving all labels.
5. Carbon: client-side period/scope filters over displayed rows (totals unfiltered, labelled).
6. Chart colours aligned to ink/red/olive in Carbon/Overview/Industrial.
7. Verify: build, 92+ backend tests, full `run-tests.cmd` (113 checks), responsive screenshots.
