# CarbonLens MSME — Phase 4 Report: Complete Frontend Experience, UX & Product Integration

Date: 11 December 2026. Baseline audit: `docs/PHASE_4_FRONTEND_BASELINE_AUDIT.md`
(written before edits). Design skill applied: **industrial-brutalist-ui**, archetype
**Swiss Industrial Print** (see §3 for the reconciliation with the Phase 4 brief).
Baseline: 92 backend tests, 113 full checks. No backend/engine/model changes in
Phase 4 (frontend-only); no existing test was modified.

---

## 1. Initial audit

Full findings in `docs/PHASE_4_FRONTEND_BASELINE_AUDIT.md`: 10 pages, single
`style.css` (317 lines), `ui.jsx` component contract, App shell navigation,
green/gradient/shadow theme, static imports (702 kB bundle), partial dashboard
sections, no drag-and-drop, no carbon filters, and exact label/title contracts
asserted by the Chromium workflows (preserved verbatim).

## 2. Existing pages and routes

All 10 pages and ids preserved: Overview, Business profile, Document intelligence,
Carbon accounting, Industrial intelligence, Recommendations, Investment optimizer,
Implementation tracking, Carbon proof passport, Green finance. No URL/route changes
(state-based shell, ids unchanged); no page or feature removed.

## 3. Design-system changes

`frontend/src/style.css` re-tokenized around the existing class contract:
- **Substrate**: matte paper `#F4F4F0` with a subtle halftone dot texture;
  surfaces `#FDFDF9`; carbon ink `#111111`; hazard red `#E61919` as the single
  structural accent (active nav bar, focus rings, stat top rules, links).
- **Geometry**: `border-radius: 0` enforced globally; soft shadows removed;
  1–2px solid ink rules compartmentalize panels, stat grids, tables, records.
- **Typography**: heavy sans for structure (800, tight tracking, uppercase page
  titles), IBM Plex Mono/Consolas stack for micro-labels, buttons, badges,
  table headers and formulas (uppercase via existing label classes only —
  accessible names of workflow-queried controls are unchanged).
- **Components**: square ink buttons (red hover), outlined secondary buttons,
  square badges with semantic print colours (deep green ok / red warn-outline),
  ink-header tables, dashed empty states, left-ruled notes, square coverage bars.
- **Charts**: series recoloured to ink (actual) / hazard red (predicted/expected);
  square bars; gridlines neutral. Reconciliation note: the Phase 4 brief asks for
  enterprise polish within the existing system and semantic colours; the brutalist
  skin is applied as tokens over existing components, with desaturated status
  colours retained for legibility — no gradients, glow, or glass effects anywhere.
- Accessibility retained and strengthened: skip-link, 3px red `:focus-visible`
  on interactive elements, reduced-motion support, tabular numerals.

## 4. Files modified

| File | Change |
|---|---|
| `frontend/src/style.css` | Full Swiss Industrial Print token/component theme (see §3); new `.dropzone` styles. |
| `frontend/src/App.jsx` | Nav regrouped (Overview/Measure/Analyze/Improve/Prove/Finance, labels unchanged); breadcrumb eyebrow (`CarbonLens MSME / <group>`); lazy-loaded non-overview pages with Suspense fallback. |
| `frontend/src/pages/Overview.jsx` | New dashboard sections B–F (below); soft-failing supplementary fetches. |
| `frontend/src/pages/Documents.jsx` | Drag-and-drop zone with client type/size validation + selected-file echo; existing labels/flow preserved. |
| `frontend/src/pages/Carbon.jsx` | Period/scope filters over displayed rows (totals explicitly unfiltered); chart colour/animation determinism. |
| `frontend/src/pages/Industrial.jsx`, `Overview.jsx`, `Carbon.jsx` | Chart palette aligned to ink/red. |
| `frontend/src/pages/Optimizer.jsx` | Loading gate until saved investment options arrive (fixes an empty-row flash/transfer race exposed by lazy loading). |
| `docs/PHASE_4_FRONTEND_BASELINE_AUDIT.md`, this report | Audit + final report. |

No backend, engine, model, dataset, or test files were modified in Phase 4.

## 5. Navigation changes

Sidebar groups reorganized to the brief taxonomy — **Overview** (Overview,
Business profile), **Measure** (Document intelligence, Carbon accounting),
**Analyze** (Industrial intelligence), **Improve** (Recommendations, Investment
optimizer, Implementation tracking), **Prove** (Carbon proof passport),
**Finance** (Green finance). Item labels/ids unchanged (workflow navigation intact);
active-page `aria-current` retained; topbar eyebrow now shows the group breadcrumb.
Mobile: horizontal scroll nav (existing behaviour), group labels hidden.

## 6. Page-by-page improvements

- **Dashboard (Overview)**: existing stat grid untouched; added *Business overview
  & data coverage* (industry/process, location, latest period, paired/unmatched
  counts), *Carbon footprint by scope* (per-scope CO2/CO2e values + completeness,
  blocked excluded), *Energy, production & intensity* (latest matched values + own
  baseline), and *Investment, impact & finance status* (recommendations, latest
  plan, impact-measured count, passports, finance completeness labelled
  "not a credit assessment"). All values from existing APIs
  (`/summary`, `/energy`, `/investment-plans`, `/investment-tracking`,
  `/evidence`, `/finance-context`); failures degrade to explicit Unavailable.
- **Document Intelligence**: drag-and-drop zone (`.dropzone`, drag-active state),
  client-side PDF/JPG/PNG + 10 MB validation mirroring backend limits, selected
  file name/size echo. Upload → extraction evidence → correction → confirm flow,
  provider choices, and manual entry unchanged; no fake progress (busy states only).
- **Carbon Accounting**: period/scope filter selects over the record list with an
  explicit "totals remain unfiltered" note and showing-count; scope labels,
  factor sources, formulas, blocked panel unchanged.
- **Industrial Intelligence**: Phase 2 content retained (energy/intensity/
  coverage/own baseline, anomaly What/How/Evidence/Hypotheses/Investigate,
  forecast replay labelling + feature consistency, benchmarks, readiness panel);
  steel-vs-textile labelling unchanged.
- **Recommendations/Optimizer/Tracking**: provenance, excluded list, budget-used
  and lifecycle displays from Phases 1–3 retained; Optimizer now shows a loading
  state instead of an editable empty row while saved options load.
- **Passport/Finance/Impact**: Phase 3 scope/coverage/impact/finance-category
  sections retained under the new theme; no certification/loan language added.

## 7. API integrations verified

Every page continues to call the same endpoints (no contract changes):
overview/summary/documents/plans/model-status, evidence/equipment/workflow,
energy/intensity/readiness, forecast/anomalies/benchmark/steel-inference,
recommendations/optimizer/actions, implementations/tracking/impact,
passport generate/PDF, finance check/context. Dashboard additions reuse
`/energy`, `/evidence`, `/investment-tracking`, `/finance-context`. Cross-engine
transitions verified end-to-end by the existing Chromium workflows M/N/O/P
(example bill → carbon → energy/production → steel inference separation;
recommendation → optimizer transfer; implementation → passport → finance).

## 8. Cross-engine workflow verification

Covered by passing workflows: confirmed bill → carbon totals (B/C/M);
energy records → BusinessEnergy stats + matched production (N);
equipment/evidence → recommendation pre-fill (O/F); recommendation →
optimizer plan (O/G); selected → tracking/implementation (P);
implementation → passport prefill + PDF (P/I/H); passport/records → finance
checklist (J/P). Where a prerequisite is missing, pages show explicit
unavailable/insufficient states instead of fabricated transitions.

## 9. Responsive screenshots

Run `test-artifacts/run-/20261211-122041-d7f928/screenshots/` (final verification):
`mobile-dashboard.png` (360px-class layout, stacked panels, scrollable nav),
`K_responsive_layout.png` (desktop + tablet + mobile checks), and per-page
desktop captures (`A`–`P`, `Z`). Visual inspection this session: paper/ink/red
theme renders consistently; no clipped content on dashboard, Documents
(dropzone + evidence table + line cards), or Carbon (filters, records, blocked
panel). The mobile nav scrolls horizontally by design (pre-existing behaviour).

## 10. Test results before and after

- Before: 92 backend tests; 113 full checks.
- After: **92 backend tests passed** (unchanged — no backend edits);
  **113 PASS / 0 FAIL / 0 BLOCKED** on the full `run-tests.cmd`
  (92 pytest + 20 Chromium workflows + restart check), confirmed on two
  consecutive runs (the first re-run exposed and led to fixing the Optimizer
  loading race described in §6; final runs:
  `20261211-121920-e345d0` and `20261211-122041-d7f928`, both 113/113).
- No UI tests were added or weakened; existing workflow assertions (exact stat
  labels, panel titles, API deep-equality) all pass unchanged.

## 11. Build results

`npm run build`: **passed**. Code-splitting now emits per-page chunks
(Business 6.5 kB, Carbon 7.6 kB, Documents 16 kB, Industrial 32 kB, Passport
13 kB, …) plus a 607 kB main bundle (Overview + recharts remain eager for
first-paint; gzip ≈176 kB, down from ≈199 kB single-bundle). Only the
pre-existing >500 kB chunk advisory remains.

## 12. Performance observations

- Lazy pages remove ~110 kB of page code from first load; the main bundle is
  still recharts-dominated via Overview/Carbon chart imports. Further splitting
  (lazy Overview charts) is possible but was judged unnecessary risk vs. reward.
- No duplicate data fetching was added on the dashboard beyond four soft-fail
  supplementary calls; existing `carbonlens:changed` refresh behaviour retained.
- No new dependencies were introduced.

## 13. Remaining issues

- Mobile sidebar group labels are hidden (pre-existing); horizontal scroll nav
  can clip trailing items at a glance (scrollable, all reachable).
- Recharts remains in the main bundle via Overview; chart animation disabled
  on Carbon bars for deterministic rendering/screenshots.
- The :5173 dev server still serves the previous build until restarted;
  isolated verification already exercised the new code.
- Dashboard supplementary panels show "Unavailable" if their optional endpoints
  fail, rather than a global error — deliberate soft-fail, documented here.

## 14. Recommended Phase 5 work

1. Authenticated accounts and server-side business isolation (replaces localStorage selection).
2. Lazy-load chart-heavy Overview sections; audit remaining bundle hotspots.
3. Table/virtualization and skeleton loaders for long inventories; saved views/filters persistence.
4. Hosted deployment pipeline (the deferred deployment phase) with the
   production build + Playwright smoke in CI.
5. Optional dark "tactical telemetry" variant of the same token system
   (skill archetype 2.2) behind a theme toggle — tokens already isolate colours.
