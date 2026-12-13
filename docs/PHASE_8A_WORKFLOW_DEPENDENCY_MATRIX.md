# Phase 8A — Workflow Dependency Matrix

Derived from source, not assumed sequence. Completion flags are exactly `backend/engines/business_context.py:workflow()` (lines 397-410). “Open” = navigation always allowed (no route guards exist). “Partial” = useful output with incomplete inputs. Distinctions used throughout:

- **Navigation access** — can the user open the page? (Always yes today.)
- **Prerequisite eligibility** — does the backend allow the final action?
- **Data completeness** — are required inputs present?
- **Successful execution** — does the endpoint produce output now?
- **Verified completion** — is there persisted evidence matching the workflow flag?

## Matrix

| Module | Purpose (actual) | Mandatory inputs | Optional inputs | Provided by | Open independently? | Useful partial result? | Completion record | Missing-input behavior | Output |
|---|---|---|---|---|---|---|---|---|---|
| **1 Business profile** | Register/select the MSME every calculation scopes to; equipment inventory | `name`, `sector`, `location` (API-required) | process, production_unit, Udyam no.; all equipment fields | User (form defaults: Textile/knitting/kg) | N/A (root entity) | Yes — profile usable immediately; completeness % shown | `Business` row; workflow flag needs **process + unit set** | Other modules show “Select a business first”; no hard stop | Selected business drives all APIs |
| **2 Document intelligence** | Upload bill → extract → human **confirm** → activities (+ manual entry alternative on same page) | Business; file (PDF/JPG/PNG ≤10 MB); to **confirm**: period `YYYY-MM` + ≥1 line item (or production qty+unit) | provider (local/tinyllama/ollama/gemini/manual), tariff, amount | User file; OCR/rules; example-doc loader (example mode) | Yes (empty states per business) | Yes — upload/extraction review works pre-confirmation | `Document.status='confirmed'` (+ activities created on confirm) | Extract 422 no-text / 503 AI-unavailable → manual entry path; confirm pre-validated client-side, server re-validates duplicates | Confirmed activities → Carbon; production records via production-type confirm |
| **3 Carbon accounting** | Persisted inventory: totals by scope, monthly trend, factor/formula per row, corrections | A business with ≥1 **confirmed** activity whose factor exists (manual entry qualifies — no document needed) | filters (period/scope), corrections | Documents confirm **or** manual activity (Documents page) | Yes | Yes — blocked rows listed with reasons; partial totals labelled | Any calculated `Emission` row (`summary.rows`) | Empty states per panel; blocked activities excluded from totals (never zero) | Totals (CO₂ vs CO₂e labelled), coverage, charts |
| **4 Industrial intelligence** | (a) Business energy intensity + own baseline + readiness; (b) steel-demo forecast/anomaly (global dataset) | Business-energy: confirmed electricity periods; baseline: ≥3 paired energy+production periods, single normalized unit. Steel demo: none (saved artifacts) | benchmark process params; production records | Carbon (confirmed activities) + Production records (BusinessEnergy form on this page) | Yes — both halves open with no business data | Yes — readiness/coverage gaps are the output; steel demo works standalone | Workflow: `Production>0 ∧ calculated rows` | Intensity `null` with reason (`production_missing/zero/invalid`); forecast for business = `insufficient_data` (steel model never forecasts the business) | Intensity series, own-baseline median, benchmark comparison, steel charts/metrics |
| **5 Recommendations** | (a) Auto observations from latest confirmed electricity; (b) quantified equipment recommendations with provenance prefill | Observations: ≥1 confirmed electricity period. Quantified: equipment type + template engineering inputs (hours/tariff/capex… per action library) | business prefill (equipment, confirmed tariff, hours); budget | Carbon/Industrial records; Business equipment; confirmed document tariff (extracted tariff = review candidate, **not applied**) | Yes | Yes — observations are findings without savings; quantified rows degrade to `insufficient_information` | Any **non-stale** `Recommendation` (hash matches current inputs) | Missing inputs listed per recommendation; stale rows flagged, selection blocked (409) | Findings/estimates with `missing_inputs`, provenance, stale badges |
| **6 Investment optimizer** | Constraint-aware selection over projects (budget, eligibility, dependencies, exclusions, overlap) | ≥1 eligible project row (cost + savings); budget/objective gave feasible set for a saved plan | carbon target; per-project edits (maintenance/lifetime/discount default 0 in UI) | Selected recommendations (`investment-options`) **or** manual project rows typed/edited in-page | Yes | Yes — run preview without saving; infeasible subsets explained | `InvestmentPlan` with `status=optimal` ∧ non-empty `selected` | Selected recommendations with incomplete estimates are `eligible=false` (shown, excluded); no feasible combo → explicit empty result | Ranked plan + totals + exclusions; saved plan feeds Implementation |
| **7 Implementation tracking** | Record real-world status/cost/date/evidence for a saved plan; compare baseline vs actual periods | To **save**: an optimal saved plan (422 otherwise). To **compare impact**: ≥2 confirmed electricity periods | cost, date, evidence refs, operating changes | Optimizer (plan); Documents/Carbon (periods) | Yes (page opens; form disabled until plan chosen) | Yes — lifecycle timeline + estimates-vs-measured distinction pre-evidence | `Implementation.status ∈ implemented/awaiting_performance_evidence/evidence_available` | No plan → form unusable (only guidance text); <2 periods → compare disabled with explanation | Lifecycle states, estimated vs measured savings, impact comparison |
| **8 Carbon proof passport** | Before/after evidence record + PDF; **draft/manual mode always available** | Manual: intervention, both periods, both energy values. Evidence-linked: implementation implemented/awaiting/evidence + implementation date between periods + confirmed energy both periods (422s) | production qty/unit, investment, tariff, document refs, source case | User-entered values **or** Implementation prefill (`passport-prefill`) | Yes — fully independent manual mode | Yes — manual passport generates with limitations; recorded-periods shortcut needs ≥2 periods | Any `Passport` row (incl. manual/reference-case — **overstates “verified”** in strip) | Prefill 422s route user back to Implementation/Documents; form itself always submittable | Passport record + PDF, scope breakdown, factor source, limitations |
| **9 Green finance** | Documentation-readiness checklist + scheme references (explicitly **not** a credit score) | None hard — checklist booleans + optional savings %/amount; `business_id` optional | all items (auto-satisfied from profile/records/project/savings when a business is selected) | Business profile, Carbon records, Optimizer savings, user checkboxes | Yes — works with no business | Yes — completeness % + missing list is the partial output | Any `FinanceAssessment` (saved on check with business context) | Missing items enumerated with `next_step` per item; schemes show unverified requirements separately | Completeness %, evidence by category, scheme cards, JSON export |

## Genuine dependency graph (edges = “provides required input to”)

```text
Business ──► Documents ──confirm──► Carbon ──► Industrial (intensity/baseline)
   │             ▲                    │  ▲            │
   │             │ manual activity    │  │ production │ (BusinessEnergy form)
   ├─────────────┴────────────────────┘  │
   │                                     ▼
   ├─► Recommendations ◄── confirmed electricity / equipment / confirmed tariff
   │        │ selected+fresh+estimated
   │        ▼
   ├─► Optimizer ──optimal saved plan──► Implementation ──implemented+dates──► Passport (evidence-linked path)
   │                                        ▲                                        │
   └────────────────────────────────────────┴── confirmed periods (both) ──────────┘
Finance ◄── profile/records/project/savings evidence (soft; standalone check also works)
Steel demo (Industrial, advanced) ──► nothing (global dataset, intentionally unlinked)
```

Key non-sequential truths the UI must communicate:

1. **Carbon does not require Documents** — manual activity entry (Documents page, bottom panel) is first-class. The strip order (documents → carbon) hides this.
2. **Industrial ≠ steel demo** — the business-value half (intensity/baseline/readiness) depends on Carbon+Production; the steel half depends on nothing and feeds nothing.
3. **Passport has two modes** — manual draft (always) vs evidence-linked (gated). The strip's single “(saved)” flag conflates them.
4. **Finance is preparatory, not terminal** — the strip correctly links “Prepare financing before implementation”, but its position last in the strip contradicts that.
5. **Optimizer is not hard-gated on Recommendations** — the UI supports edited/manual project rows; selected recommendations are a convenience source, not a prerequisite.

## Backend changes needed for faithful UX (for 8B, not done here)

| Need | Change |
|---|---|
| Explain *why* a stage is pending | Extend `workflow()` response with per-stage `missing: [...]` reasons + `next_action` target (purely additive JSON; no contract break if fields are added) |
| Distinguish passport modes | Add `passport_mode: manual\|evidence_linked` (or counts by verification status) to workflow counts |
| Capability truth | Health/local-model endpoints already expose the facts; frontend must consume them (see navigation audit) instead of static strings |

No schema or API-contract break is required for the 8B redesign.
