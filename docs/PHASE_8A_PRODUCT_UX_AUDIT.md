# Phase 8A — Product UX Audit

Status: **AUDIT ONLY — no code was modified.** Scope: the deployed CarbonLens application (nine modules) inspected from source (`frontend/src`, `backend/`, `tools/automate.py`, `tests/browser/workflows.cjs`) plus the Phase 7A live/local evidence.

---

## 1. Overall assessment

CarbonLens is a **functionally complete, unusually honest** product: calculations carry provenance, blocked values stay blocked (never zero-filled), steel-demo models are labelled as steel-only, finance is a checklist (not a credit score), and ownership failures are uniform 404s. The engineering trust model is strong.

The **experience model is weak** in exactly the ways the sponsor suspected: the UI presents nine modules as a rigid linear sequence (`workflow-strip` + Previous/Continue), while the backend actually supports a dependency graph with independent entry points. Navigation is state-only (no URLs), scroll/focus/form state are not managed across pages, pending states don't say what's missing, and several status labels are static strings that don't reflect live capability (worst: a hardcoded “No authentication” banner shown even in production).

**Verdict: keep the product and its evidence discipline; redesign the journey, navigation and status communication in Phase 8B. No backend redesign is required — the dependency truth already exists in `backend/engines/business_context.py:workflow()`; the frontend simply doesn't surface it faithfully.**

## 2. Architecture inventory (actual)

| Layer | Implementation |
|---|---|
| Frontend | React 19 + Vite, **no router** — `page`/`selectedId` state in `frontend/src/App.jsx:98-112`; lazy pages via `React.lazy` (App.jsx:61-69); shared `Panel/Field/Stat/Badge/DataTable` in `components/ui.jsx`; Recharts charts |
| Pages | Overview, Business, Documents, Carbon, Industrial (+`BusinessEnergy`), Recommendations, Optimizer, Implementation, Passport, Finance (`frontend/src/pages/*`) |
| Shell | Sticky forest sidebar (groups Overview/Measure/Analyze/Improve/Prove/Finance, `NAV` App.jsx:71-94), topbar (business selector + ML badge), context banner, workflow strip (App.jsx:274-300), footer |
| State | Selected business persisted to `localStorage` (`carbonlens.business`); workflow refreshed via `GET /{id}/workflow` on mount and on the `carbonlens:changed` window event (api.js:48); **all form state is per-page `useState`, lost on unmount** (pages keyed by `${page}-${business.id}`, App.jsx:281) |
| Backend | FastAPI, 66 `/api/*` paths, SQLAlchemy; auth via HttpOnly cookie sessions; ownership via `assert_*_access` (uniform 404) |
| Completion logic | `business_context.workflow()` flags: business(process+unit), documents(any confirmed), carbon(any calculated row), industrial(production>0 ∧ calculated), recommendations(any non-stale), optimizer(optimal+selected plan), implementation(status∈implemented/awaiting/evidence), passport(any row), finance(any assessment) |
| AI/OCR | Rules (default) + OCR; TinyLlama via localhost Ollama (`tinyllama_engine.py`, evidence-validated, rules fallback); Gemini optional/external-gated; steel HistGB/IsolationForest artifacts (global demo dataset) |

## 3. Top 10 issues (ranked)

| # | Severity | Issue | Evidence |
|---|---|---|---|
| 1 | **High** | **False production banner:** context banner always says “Local demonstration environment \| No authentication” (App.jsx:267), even when logged-in production auth is enforced. Destroys trust and contradicts `auth_required`. | Confirmed defect |
| 2 | **High** | **Linear-sequence misrepresentation:** workflow strip + Previous/Continue imply 9-step order; backend dependencies are a graph (manual carbon entry needs no documents; passport/finance work standalone; optimizer accepts manual projects). Users are blocked/confused by a fiction. | Confirmed (App.jsx:274-300 vs `business_context.workflow`, passport/finance optionality) |
| 3 | **High** | **No URL routing:** Back/Forward/refresh lose the page (always Overview); no deep links; browser history meaningless in a 9-module product. | Confirmed (App.jsx:99 `useState('overview')`, no router dependency) |
| 4 | **High** | **Pending without explanation:** strip shows “(pending)” with no missing-input reason or destination; users can't tell what to do next. Backend knows (statuses/counts) but the frontend doesn't surface reasons. | Confirmed (App.jsx:276; `workflow()` returns booleans only) |
| 5 | **Medium** | **Scroll/focus not managed on navigation:** `setPage` never resets scroll or moves focus; navigating from a scrolled page lands mid-page; skip-link target (`#main-content`, tabIndex -1) is never focused programmatically. | Confirmed (App.jsx:195, 277, 296-300) |
| 6 | **Medium** | **Unsaved form state lost on navigation/business switch** (keyed remount). Only a small-print note warns Continue doesn't save. Long forms (Passport 14 fields, Documents review) are the risk. | Confirmed (App.jsx:281-282; footer note :299) |
| 7 | **Medium** | **Misleading AI/capability labels:** sidebar footer is a static string (“Local document extraction · Gemini optional”, App.jsx:222); health `document_provider=tinyllama_with_validated_rules_fallback` is hardcoded (main.py health); Documents defaults to TinyLlama with **two** options both labelled “(default)” (Documents.jsx:72, 339) — on Render it silently falls back to rules while the UI says “TinyLlama interpretation”. Topbar “ML models loaded” (steel artifacts) reads as general readiness. | Confirmed defects |
| 8 | **Medium** | **Carbon page can't add data:** empty state says “Confirm a document or add a manual activity” but offers no button/link; manual entry lives at the bottom of the Documents page. The most common first action is undiscoverable from where the empty state appears. | Confirmed (Carbon.jsx:128-130) |
| 9 | **Medium** | **Validation errors are global-only:** `onError` banner at page top; no inline field errors, no scroll/focus to the invalid field. On long pages (Documents/Passport) the error may be off-screen. | Confirmed (App.jsx:271; `Field` ui.jsx:34-42 has static hint only) |
| 10 | **Low–Med** | **Dashboard duplication & length:** hero stats duplicate the stat-grid; a workflow stat row repeats the same counts (Overview.jsx:221); “Uploaded files stay local” (Overview.jsx:291) is false in production (Supabase bucket). Monthly chart sits far below the fold. | Confirmed |

## 4. Cross-cutting findings

- **Strengths to preserve:** provenance everywhere (factor source/formula in Carbon rows; evidence tables in Documents; finance evidence categories with next steps); explicit “Unavailable — not zero” language; steel-demo labelling; passport limitations; finance disclaimer (“not a credit assessment”); uniform-404 ownership; reduced-motion support (CSS + `AnimatedNumber` guard, ui.jsx:116).
- **Demo vs production separation is half-done:** example businesses are labelled (EXAMPLE prefix + banner + `ExampleWorkspace` mode), but the banner's second sentence leaks into real production use, and the guided-example strip looks identical to the real-business strip. First-time prod users get demo-flavoured chrome with no demo.
- **Guided Example** (`/api/examples/initialize`, journey.py:173) auto-creates a business and jumps to Documents; the strip then tracks example stages. It works (Phase 7A M/N flows PASS) but offers no bounded “tour” — users land mid-flow on Documents with a strip of buttons, several of which lead to empty states without explanation.
- **State refresh:** every non-GET dispatches `carbonlens:changed` (api.js:48) → workflow refetch. Correct but invisible; combined with keyed remounts it can feel like pages reset.

## 5. Evidence & testing (Stage 9 summary)

Existing harness (`run-tests.cmd`: 123 pytest + 20 Chromium workflows + restart persistence; Phase 7A run 144 PASS) covers desktop (1440px) and mobile (390px), first-time (registration), returning (restart), incomplete/no-data/insufficient-data states, validation negatives (409/422), and TinyLlama-available inference. **Gaps:** no tablet viewport (~768px) test despite breakpoints at 1000/820/600px; no Back/Forward/refresh-routing tests (impossible today — no URLs); no scroll-position or form-preservation assertions; AI-unavailable UI state is covered at API level (`local_rules_fallback`) but not asserted in the browser. Full matrix in `PHASE_8A_WORKFLOW_DEPENDENCY_MATRIX.md` §5 and the navigation audit.

## 6. Readiness verdict

| Category | Status |
|---|---|
| Functional completeness | **PASS** |
| Evidence/provenance honesty | **PASS** (minor label defects above) |
| Journey & dependency communication | **FAIL — redesign required (8B)** |
| Navigation/routing/scroll | **FAIL — redesign required (8B)** |
| AI status transparency | **FAIL (labels) / PASS (behavior)** |

No code changes were made in Phase 8A. Implementation order and the 8B test strategy are in `PHASE_8A_PROPOSED_USER_JOURNEY.md` §6 and `PHASE_8A_NAVIGATION_AND_SCROLL_AUDIT.md` §5.
