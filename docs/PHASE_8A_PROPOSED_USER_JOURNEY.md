# Phase 8A — Proposed User Journey (Phase 8B Specification)

Design constraint: **no forced nine-step wizard.** The backend dependency graph (see the matrix doc) has one true root (Business), two independent evidence producers (Documents, manual entry), and otherwise soft/feed-forward dependencies. The journey below mirrors that graph.

## 1. First-run experience (new authenticated user, no businesses)

Current behavior: AuthGate → Overview with “No business selected” + two undifferentiated CTAs (*Start My Business* / *Explore a Guided Example*) + full nav/strip chrome. Proposed:

1. **Single primary path:** one hero card — “Create your business profile” (name/sector/location; 60 seconds) with secondary text-link “or explore the guided example first”. The example is a *parallel track*, visually distinct (amber/EXAMPLE styling already exists in data), never interleaved with real-data chrome.
2. **After first business:** Overview becomes the workspace (below). A slim **getting-started checklist** (dismissible, persisted per user in localStorage) replaces the 9-button strip:
   - [ ] Add your first bill or record (manual entry offered inline — see §3)
   - [ ] Confirm one record → see your footprint
   - [ ] Add monthly production → unlock intensity baseline (≥3 paired months)
   - [ ] (Optional) Turn a recommendation into a plan
3. **Resume:** returning users land on Overview with the checklist still visible until complete; “Resume” scrolls to the next-action card, not a guessed module.

Experienced users: checklist dismiss (“Don’t show again”) + sidebar remains fully navigable at all times (no locks, ever — gates are advisory explanations, not navigation blocks).

## 2. Module explainers (where the strip fails today)

Every module page already has a subtitle; standardize a one-line **purpose + you-need + you-get** header (icons + text, no new copy claims beyond backend truth):

| Module | Purpose line | You need | You get |
|---|---|---|---|
| Business profile | “Who this footprint belongs to” | Name, sector, location (+ process/unit for benchmarks) | Selected business context for every page |
| Document intelligence | “Turn bills into reviewed data” | A bill file **or** manual values | Confirmed activities (review required) |
| Carbon accounting | “Your footprint from confirmed records” | Any confirmed activity (manual counts) | Totals by scope, factor provenance, blocked list |
| Industrial intelligence | “Is energy use improving?” | Confirmed electricity (+ production for intensity) | Intensity, own baseline (≥3 paired months), gaps explained |
| Recommendations | “What could save energy?” | Latest confirmed usage; equipment specs for savings | Observations now; quantified savings when inputs complete |
| Investment optimizer | “Pick the best-value bundle” | One costed project option + budget | Feasible ranked plan (nothing saved until you save it) |
| Implementation tracking | “Did it actually happen — and did it work?” | A saved optimal plan; periods before/after | Lifecycle + measured (not estimated) impact |
| Carbon proof passport | “Evidence pack you can share” | Two periods’ energy (manual form always available) | Passport record + PDF with limitations |
| Green finance | “Are your documents ready?” | Checklist evidence (much auto-filled) | Completeness % + missing items (not a credit score) |

Effort hints (supportable, copy-only): bill upload ≈ 2 min; manual activity ≈ 1 min; production record ≈ 30 s. Do not fabricate % completions.

## 3. Next-action engine (replaces linear strip + Previous/Continue)

A single **Next action** card (Overview top + slim variant elsewhere) computed from the extended workflow response (§ matrix doc backend add-ons):

```text
no business                → Create business profile            [Business]
no confirmed activity      → Add a bill or record manually      [Documents]
confirmed, no production   → Add production for intensity       [Industrial]
paired < 3                 → Keep adding months (baseline at 3) [Industrial]
no fresh recommendation    → Review recommendations             [Recommendations]
nothing selected           → Select an opportunity to cost it   [Recommendations]
no optimal plan            → Build an investment plan           [Optimizer]
plan saved, not implemented→ Track implementation               [Implementation]
implemented, <2 periods    → Confirm post-implementation bills  [Documents]
passport missing           → Build evidence passport            [Passport]
otherwise                  → Prepare finance checklist          [Finance]
```

Each module's pending state gets the same treatment inline: the missing input, why it matters, and a button to the module that supplies it (e.g., Implementation with no optimal plan → “Create an investment plan” button instead of a disabled form).

## 4. Guided Example redesign

Current: one-click initialize → thrown onto Documents; strip identical to real flow. Proposed:

- Example track keeps its distinct banner (“You are viewing example data — nothing here is your real footprint”) and a **numbered tour only inside the example**, ending with “Now do this with your real bill” → creates/Selects real business → Carbon manual entry.
- Example state must never leak into real-business chrome (separate `mode` styling on strip/cards), and exiting the tour returns to the pre-tour page/business.
- Keep the existing honest labelling (“EXAMPLE … simulated input, actual engine calculations”).

## 5. Navigation architecture (summary; detail in navigation audit)

- **URLs for every module** (`#/overview`, `#/documents`, … or History API): deep-linkable, Back/Forward correct, refresh-safe. Business stays in the topbar selector (persisted as today).
- Sidebar groups stay (they map to jobs: Overview / Measure / Analyze / Improve / Prove / Finance) but each item gains a **status dot + missing-input tooltip** (e.g., Industrial: amber “needs production”) instead of a linear position.
- Remove Previous/Continue footer buttons (sequence fiction). Replace with the Next-action card.
- Mobile: existing drawer is correct; workflow-strip becomes horizontally scrollable chips or the checklist card — never nine squeezed buttons.

## 6. Implementation order for 8B

| Pri | Item | Type |
|---|---|---|
| P0 | Truthful chrome: context banner from auth/health/business mode; capability-aware sidebar/topbar status; Documents provider default from capability (rules on Render) | Frontend only |
| P0 | URL routing + scroll-to-top/focus on navigate + Back/Forward | Frontend only |
| P1 | `workflow()` additive fields: per-stage `missing[]`, `next_action`, passport mode counts | Backend (additive) + frontend |
| P1 | Next-action card + pending explanations with deep links; Carbon “Add activity” CTA; Implementation no-plan guidance; hide simulated checkbox for non-example users | Frontend |
| P1 | Inline validation errors with scroll+focus to first invalid field; draft persistence per business/page | Frontend |
| P2 | Dashboard de-duplication (one source per stat), Passport evidence-vs-manual tabs, Recommendations observations/quantified separation | Frontend |
| P3 | Visual polish pass within existing design system; tablet (768px) test coverage | Frontend + tests |

## 7. Testing strategy for 8B

Extend `tests/browser/workflows.cjs` (keep the 144-check baseline green):

1. Routing: navigate each module, assert URL + Back/Forward + refresh restore page & business.
2. Scroll/focus: navigate from a scrolled page → top=0, focus on main heading; validation error → field focused & visible.
3. Draft preservation: type in Passport/Documents, navigate away/back → values intact; switch business → drafts scoped correctly.
4. Journey states: first-run (no business), incomplete profile, no documents, no carbon rows, <3 paired periods, AI-unavailable production mode (provider defaults to rules, labels truthful) — screenshot each at 1440/768/390.
5. Regression: all Phase 7A workflows unchanged; new `workflow()` fields covered by backend tests.
