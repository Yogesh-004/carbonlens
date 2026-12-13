# Phase 8B — Complete Product Redesign Report

Status: **COMPLETE — all tests pass; committed and pushed (see §9).**
Baseline preserved: 123 backend tests + 144 harness checks → now **125 backend tests + 147 harness checks = 149 PASS / 0 FAIL / 0 BLOCKED** (1 warning: library deprecation notice). No backend calculations, security controls, schemas, or API contracts were changed (one additive `workflow()` response enrichment only).

---

## 1. Old vs new structure

| Aspect | Before (Phase 7A) | After (Phase 8B) |
|---|---|---|
| Navigation | State-only page switching; no URLs | **Hash URLs per module** (`#/overview`, `#/documents`, …): deep links, refresh-safe, Back/Forward correct |
| Sidebar groups | Overview / Measure / Analyze / Improve / Prove / Finance (linear flavour) | **Workspace / Measure / Analyze / Improve / Prove & Finance** — organizational groups, explicitly not stages; status dots show missing inputs |
| Workflow strip | 9 numbered buttons “(saved)/(pending)” + Previous/Continue footer implying sequence | **Next-action card** (reason + deep link) + status chips naming the *missing input* per module; linear footer removed |
| Scroll/focus | Preserved mid-page scroll; focus abandoned | Forward nav: scroll-to-top + focus to main; Back/Forward: per-page scroll restoration (session map) |
| Form state | Destroyed on navigation/business switch | **Session drafts** per business for Passport form and Document review (meta/lines/production), cleared on successful save |
| Validation | Global banner only | Inline field errors (`aria-invalid`, described-by) + focus-first-invalid; global banner retained for server errors |
| Capability labels | Static strings (“No authentication”, “Gemini optional”, dual “(default)” providers) | Live-derived: auth/demo-aware banner, sidebar shows Ollama/Gemini/OCR states from health + local-model endpoints, steel badge labelled as steel demo |
| Provider default | TinyLlama always default | Defaults to TinyLlama **only if connected**, else local rules; user override respected |

## 2. Navigation architecture

- Hash router in `App.jsx`: `pageFromHash()`, `navigate(id)` sets `#/<id>`; `hashchange` drives `setPage`; `popstate` flags scroll restoration; scroll positions kept in a ref map keyed by page; initial load `replaceState`s to `#/overview` only when no hash present.
- Sidebar buttons keep exact accessible names (`aria-label` added so status decorations don't change them) — existing harness `nav()` helpers unaffected.
- AuthGate unchanged: deep-linked hash survives login (hash is never cleared by auth flows).
- Mobile/tablet (≤820px): existing drawer + scrim retained; workflow chips wrap inside the next-action card (no squeezed 9-button row); topbar is now sticky with backdrop blur on all sizes.

## 3. Workflow integration (backend, additive only)

`business_context.workflow()` now also returns, per stage, `missing: [...]` (human-readable missing inputs) and a top-level `next_action: {stage, label, reason}`, plus `counts.passport_evidence_linked`. Existing fields (`stages[].complete`, `next_stage`, `counts`, `mode`) are unchanged — backward compatible. Covered by `tests/test_phase8b_workflow.py` (2 tests: missing-input explanations + next-action targeting; completion still requires process+unit only).

Frontend consumes this verbatim (no re-derived dependency engine): sidebar dots/tooltips, next-action card, and chip states all render server-provided reasons.

## 4. Module-by-module changes

| Module | Changes |
|---|---|
| Overview | Removed duplicate workflow stat row; hero/next button uses `next_action` label; “files stay local” → “private CarbonLens storage” |
| Business profile | Unchanged functionally; inherits routing/drafts chrome |
| Document intelligence | Provider defaults from actual Ollama connectivity (rules when offline, honest labels); **review drafts persisted** per business+document (restored with notice, cleared on confirm); period validation inline with focus |
| Carbon accounting | Empty state gains **“Add a bill or manual activity”** CTA to Documents |
| Industrial intelligence | Unchanged content; inherits routing/status chrome (steel demo remains clearly labelled) |
| Recommendations | Explicit **Refresh observations** button (auto-load retained for compatibility) |
| Investment optimizer | Unchanged; inherits routing/status chrome |
| Implementation tracking | “Simulated” checkbox only rendered in example mode (was a dead control for real users) |
| Carbon proof passport | **Form draft persisted** per business; inline validation (period format, energy ≥ 0, intervention required) with focus to first invalid field; draft cleared on successful generate |
| Green finance | Unchanged; inherits routing/status chrome |

## 5. Design-system changes (`style.css`, `components/ui.jsx`)

- Preserved: warm ivory/forest/emerald tokens, radii, shadows, tactile pill buttons, orbs, reduced-motion handling.
- Added: sticky topbar, next-action card, status chips (`done`/missing tones), sidebar status dots, `.field-error` + `aria-invalid` ring, `.sr-only` utility.
- `Field` now supports `error` (aria-invalid + described-by + alert text). Draft helpers `loadDraft/saveDraft/clearDraft` (sessionStorage, best-effort) added to the shared UI kit.

## 6. Routing, scrolling, drafts, validation — behavior

- Deep link → correct module on load; refresh preserves module + business (localStorage, unchanged).
- Forward navigation → top + focus main; Back/Forward → previous scroll position restored.
- Drafts survive module navigation and business switching (scoped keys), cleared on save; unsaved server data is never overwritten silently (draft wins only for the exact document/business opened).
- Validation: Passport (period regex, energy, intervention) and Documents (period) validate client-side with inline errors + focus; server errors still surface via the global banner with `detail.errors` flattened (api.js unchanged).

## 7. Accessibility & responsive testing

- Focus-visible rings retained; skip-link retained and now also used by programmatic navigation focus.
- Motion: existing global `prefers-reduced-motion` CSS + `AnimatedNumber` guard unchanged.
- Viewports verified by harness: 1440px desktop, **768px tablet (new)**, 390px mobile — no horizontal overflow (`scrollWidth <= innerWidth` asserted at 768 and 390). Screenshots inspected: tablet drawer layout, next-action card, inline validation state.

## 8. Test results

| Suite | Result |
|---|---|
| Backend pytest (full) | **125 passed** (123 baseline + 2 new workflow tests), 1 library deprecation warning |
| Frontend build | **PASS** |
| Browser harness (`run-tests.cmd`) | **149 PASS / 0 FAIL / 0 BLOCKED** — includes new `Q_url_routing` (deep link/refresh/Back/Forward), `R_draft_persistence`, `S_inline_validation`, and tablet check inside `K_responsive_layout` |
| Console/network | Only expected negative-path 409/422 entries; no 5xx; Z_browser_health PASS |

One regression was caught during 8B testing (Documents draft effect referenced `production` before initialization → blank page) and fixed before the final green run; the harness now guards it via B_* workflows.

## 9. Git release

Staged explicitly (no `git add -A`): redesigned frontend (`App.jsx`, `style.css`, `components/ui.jsx`, Overview/Carbon/Documents/Implementation/Passport/Recommendations pages), additive backend workflow enrichment, new tests (`test_phase8b_workflow.py`, `workflows.cjs` additions), and documentation (Phase 7C-2 reports, Phase 8A audit set, this report). Excluded: `.agents/` (local skill-install artifact), `.env.supabase`, DB dumps/backups, SQLite/uploads, test artifacts. Staged-diff secret scan: clean (placeholders/AWS-example vectors only). Commit message: `feat(ux): Phase 8 product redesign — routing, workflow guidance, drafts`. Normal fast-forward push; local HEAD verified equal to `origin/main` (see operator report for the hash).

## 10. Remaining limitations

- Hash routing (deliberate: zero server config, works from single-origin Docker serving); History-API routing would need SPA fallback config on Render.
- Drafts are sessionStorage-only (per tab/session), not server-synced across devices.
- Carbon/Industrial/Optimizer/Business/Finance pages inherit the new chrome but received no bespoke form redesign beyond 8A quick wins (their 8A findings were mostly chrome-level).
- `--proxy-headers` hardening remains deferred (deploy-time decision from Phase 7C-2; unrelated to this frontend release).
- Production (Render) still runs the pre-8B frontend until the next approved deploy of this commit; synthetic-record cleanup remains undecided by the operator.

**Phase 8B complete.** The live production app was not modified during development (local redesign + tests only); it updates on the next approved Render deploy/pull of `main`.
