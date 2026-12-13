# Phase 8A — Module-by-Module UX Review

Per-module findings from source inspection. Tags: **[DEFECT]** confirmed from code · **[REC]** recommendation for 8B · **[KEEP]** strength to preserve. Cross-cutting chrome defects (false “No authentication” banner App.jsx:267, static sidebar capability text :222, linear strip :274-300) apply to every module and are listed once in the product audit.

---

## 1. Business profile (`pages/Business.jsx`)

- **Heading/intro:** “Register an MSME — Minimum fields are required; the rest improve applicability checks.” Clear. **[KEEP]**
- **Forms:** name/sector/location required; process (select, defaults knitting) + unit (free text, defaults kg) — defaults make the workflow `business` flag pass silently; a user who never touches them gets a “complete” profile that may mislead benchmarks. **[REC]** mark process/unit as “used for benchmarks/intensity” with required indicators, or derive completion from real input.
- **Validation:** HTML-required + server errors via global banner only. **[DEFECT]** no inline errors (see navigation audit §2.5).
- **Empty/loading:** “No business selected” empty state exists; equipment panel empty state good.
- **Success:** notice “Next step: Upload business documents…” (Business.jsx:64) — good, but *Save & Upload Documents* submitter branch (line 65) is a second submit button outside `.form-actions` alignment; visual hierarchy confusing. **[REC]**
- **Provenance:** completeness bar counts 6 fields incl. optional Udyam — a 3-field valid profile shows 50% with no explanation of which fields matter for what. **[REC]** tie completeness to downstream uses (process/unit → benchmarks; registration → finance item).

## 2. Document intelligence (`pages/Documents.jsx`, 555 lines)

- **Heading/intro:** 4-step context banner (Upload → Extract locally → Review/confirm → Calculate) — the clearest journey copy in the app. **[KEEP]**, but step 2 says “Extract locally” while the provider select defaults to TinyLlama (below).
- **[DEFECT] Provider default confusion:** `useState('tinyllama')` (:72); select offers *two* “(default)” labels — “TinyLlama local interpretation (default)” and “Local OCR + rules (default)” (:339). On Render (no Ollama) TinyLlama silently degrades to rules (`local_rules_fallback`, verified live) while the busy note claims “TinyLlama interpretation with evidence validation” (:266). Fix in 8B: default must come from capability (`/api/local-model-status` + health), label honestly (“TinyLlama — not connected; rules will be used”).
- **Forms/validation:** period required (client + server), line items required pre-confirm; server re-validates duplicates/tariff review. Inline errors missing (global banner). Tariff hint is exemplary (“blank leaves any extracted tariff unconfirmed”). **[KEEP]** hint pattern; **[REC]** replicate for period/quantity.
- **States:** upload/extract/confirm busy states with messages; 503 extraction → inline manual-entry guidance (no invented values) **[KEEP]**; empty line-item state explains emissions wait for confirmation **[KEEP]**.
- **Provenance:** strongest in app — source-text evidence table (field/value/evidence/review status), extraction warnings, provider named per result. **[KEEP]**
- **Actions:** “View calculated carbon emissions” appears only after confirmation — good next-step pattern to generalize.

## 3. Carbon accounting (`pages/Carbon.jsx`)

- **Heading/intro:** summary note states partial-inventory semantics precisely. **[KEEP]**
- **[DEFECT] No way to add data here:** empty state (“Confirm a document or add a manual activity, then calculate”, :128) has no CTA to the manual-entry panel (which lives at the bottom of Documents). Dead-end empty state.
- **Forms:** correction quantity inline per row (good); filters affect list only (labelled **[KEEP]**).
- **Provenance:** formula line + factor table (id/source/gas/value/kg) per row — exemplary. **[KEEP]**
- **States:** blocked list with codes/reasons; Scope 3 panel honestly scoped. Loading/no-business states present.

## 4. Industrial intelligence (`pages/Industrial.jsx` + `components/BusinessEnergy.jsx`)

- **Structure:** `BusinessEnergy` (business intensity/readiness + production form + steel inference demo) renders first; steel analytics sit inside a collapsed `<details>` “Advanced Analytics” (:118) — good separation in principle. **[KEEP]**
- **[REC] Headline competition:** the page title is “Industrial intelligence” (sidebar) while the workflow stage completes on *production records*, and the most impressive content (steel charts) is the demo. First-time users run steel inference (index input, “Run real steel model inference”) believing it's their forecast. BusinessEnergy copy does label it (“never a textile monthly forecast”) — keep labeling, demote demo further / rename page emphasis to “Energy intensity & readiness” with demo as appendix.
- **Gates explained well:** paired-period counts, “Needs 3+ paired periods”, unmatched-period lists, forecast `insufficient_data` message. **[KEEP]** — this is the pending-state pattern the other modules should copy.
- **Benchmark:** labelled screening comparison with boundary caveats. **[KEEP]**

## 5. Recommendations (`pages/Recommendations.jsx`)

- **[DEFECT pattern]** Page mount auto-POSTs `/analyze` (observations) on every visit (:51) — navigation has a side effect (new recommendation rows when inputs changed; stale-hash handling exists server-side). Users opening the page to *read* silently mutate state. **[REC]** explicit “Refresh observations” button; show “based on records as of …” timestamp.
- **Two systems, one page:** auto observations (top) vs quantified engineering form (below) with no visual separation of “observed now” vs “estimate with your inputs”. Provenance section (input prefill sources) is strong **[KEEP]**; extracted-unconfirmed tariff correctly not applied.
- **Selection gate explained only on failure:** select requires fresh hash + capex/savings (409/422 server messages). **[REC]** inline eligibility checklist per row (missing inputs already returned — surface them as the selection blocker).

## 6. Investment optimizer (`pages/Optimizer.jsx`)

- **Intro:** constraint summary accurate (budget/eligibility/dependency/exclusion). Budget slider + numeric field dual control **[KEEP]** (numeric authoritative, labelled).
- **[REC] Silent defaults:** annual maintenance and discount rate default to `0` in row state (`?? 0`, :225-227) while lifetime defaults blank — inconsistent: 0-cost/0-discount reads as measured. Mark as assumptions with provenance “assumed 0 — edit if known”.
- **Empty states:** “No feasible combination” panel exists; ineligible options shown excluded with reasons. **[KEEP]**
- **Linkage:** options prefill from *selected* recommendations; if none selected the panel is empty with editing possible — the dependency should be stated inline (“Select a recommendation first, or add/edit options below”) **[REC]**.

## 7. Implementation tracking (`pages/Implementation.jsx`, 31 lines)

- **[DEFECT] Simulated checkbox shown to everyone** (:20): backend rejects `simulated=true` outside example workspaces (422). Real users see a control that cannot work. Hide unless `workflow.mode==='example'` (the Fill Example button already follows this pattern, :22).
- **Density:** entire module (form + records + lifecycle timeline + impact compare) in one Panel on one long page; compressed one-line JSX makes maintenance risky. **[REC]** split into “Record implementation” / “History & lifecycle” / “Measure impact” sections with the impact tools gated on ≥2 periods (already messaged :27).
- **Status enum raw labels** (`awaiting performance evidence` etc.) without definitions. **[REC]** helper text per status (planned ≠ approved ≠ implemented ≠ evidence available).
- **Success:** save message points to Documents for evidence upload — good cross-link **[KEEP]**.

## 8. Carbon proof passport (`pages/Passport.jsx`)

- **[DEFECT] Completion overstatement:** workflow marks passport “complete” for *any* row incl. manual/reference-case drafts, while the record itself carries `verification_status` (warn-toned). Strip “(saved)” reads as verified. **[REC]** workflow should report mode (manual draft vs evidence-linked) per matrix doc.
- **Structure:** evidence-linker panel → saved-evidence panel → 14-field manual form → reference cases → result. The always-available manual path is buried under prerequisites for the linked path; first-time users face the longest form in the app with only “YYYY-MM” hints. **[REC]** tabs: “Use my records” (default when evidence exists) vs “Enter values manually”; required-field markers.
- **Provenance/interpretation:** `[KEEP]` — methodology formula, factor source, limitations list, signed direction (increases stay increases), “not a certified carbon credit”.

## 9. Green finance (`pages/Finance.jsx`)

- **Clarity:** **[KEEP]** — subtitle, disclaimer, per-item source + next-step, “not a loan approval probability” repeated at point of use.
- **Auto-fill opacity:** `finance-context` preloads last assessment inputs on business change (:35) with no “restored from your last check” cue; checkbox state changes look manual. **[REC]** provenance line (“3 items satisfied from your records”).
- **Standalone ambiguity:** with no business selected the form still submits (business_id null) — fine functionally, but nothing explains that results won't persist. **[REC]** hint under the form.
- Export JSON button **[KEEP]** (client-side, no server round-trip).

## 10. Dashboard / Overview (`pages/Overview.jsx`)

- **[DEFECT] Misleading provenance line:** “Uploaded files stay local” (:291) is false in production (Supabase bucket). Fix text to “…stay in your private CarbonLens storage”.
- **Duplication:** hero stats ≈ stat-grid ≈ workflow stat row (same numbers three times). **[REC]** hero = footprint + coverage + next action only; delete the workflow stat row; keep one stat grid.
- **Empty states:** charts degrade to explicit Empty panels (**[KEEP]**, never fake zeros — `fmt` renders `—` for null, ui.jsx:193).
- **Next step button** uses raw stage id text (`workflow.next_stage.replaceAll('_',' ')`, :122) — label it with the human module name + reason.
- **System status panel** mixes product status (backend, factors) with demo artifacts (steel ML, Gemini) without capability context — tie to the capability contract in the journey doc.

## 11. Visual design notes (Stage 8)

**[KEEP]** the established system wholesale: ivory surfaces, forest rail, emerald/teal accents, 14–18px radii, soft layered shadows, tactile pill buttons, restrained motion + global reduced-motion CSS (style.css:470). Findings are hierarchy, not reskinning:

- Panel uniformity: nearly every block is an identical white card → weak scanning hierarchy on long pages (Documents, Passport, Industrial). **[REC]** tint/weight variation for primary vs secondary panels (already partially done via hero/context-banner; extend sparingly).
- Amber/warn is overloaded: demo banners, steel warnings, finance disclaimers, and blocked states share one tone. Reserve warn for *attention needed*, use neutral/info for factual caveats. **[REC]**
- Mono eyebrow labels (10px, `--faint #8a978d` on ivory ≈ low contrast for small text) — verify ≥4.5:1 for body-size text in 8B; labels are decorative-ish but carry structure.
- Dense tables (12.5px) with hover-only affordances; mobile stacking is handled (600px breakpoint) — no horizontal overflow found in harness. **[KEEP]**
- Workflow strip chips at 11.5px with `(saved)/(pending)` text — pending has no color differentiation. **[REC]** status color + reason tooltip (not color-alone: keep text).

## 12. Priority ranking for 8B

1. Truthful chrome/capability labels (banner, sidebar footer, provider default, “stay local”) — **P0, copy/config only**.
2. URL routing + scroll/focus management — **P0 frontend**.
3. `workflow()` additive `missing[]`/`next_action`/passport-mode + Next-action card + pending explanations — **P1**.
4. Carbon add-data CTA; Implementation simulated-checkbox gating; Recommendations refresh-on-demand — **P1 quick wins**.
5. Inline validation + draft persistence — **P1**.
6. Dashboard de-duplication; Passport tabs; Industrial headline demotion of steel demo — **P2**.
7. Tablet-viewport + routing/scroll/draft browser tests — **P2 with implementation**.
