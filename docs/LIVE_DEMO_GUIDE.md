# CarbonLens Live Demo Guide

A reproducible walkthrough of the full verified workflow. Everything below
uses the real engines; demo data is generated on the fly and explicitly
labelled. Two ways to run it:

- **Automated (recommended proof):** `run-demo.cmd` opens visible Chromium,
  executes the guided example against isolated services, and leaves the
  dashboard open. `run-tests.cmd` is the headless equivalent used for CI.
- **Manual:** start the app, register, then follow the steps below.

## Prerequisites

- Backend + frontend running (local: `start-local.cmd`; production:
  see `docs/PHASE_5_DEPLOYMENT_DECISION.md`).
- For the authenticated path: auth enabled (`APP_ENV=production` with
  `CARBONLENS_REQUIRE_AUTH=true`, or `CARBONLENS_REQUIRE_AUTH=true` locally),
  then register a demo account, e.g. `demo@carbonlens.local` / a password you
  invent for the demo instance. In anonymous local mode just open the app.
- No Gemini key or Ollama is required; extraction falls back to local
  rules/OCR and then manual entry.

## Demo account & data strategy (never mix with real records)

- Create a **separate demo user**; their businesses are private to that account.
- In the Guided Example flow (`Explore a Guided Example` on Overview), the app
  creates an explicitly labelled `EXAMPLE …` business whose PDFs say
  "SIMULATED INPUT" — those are the sanctioned demo records.
- Never upload real customer bills into a demo account that will be shared.

## Walkthrough (expected behaviour at each step)

1. **Register / sign in** (auth mode) or land on the dashboard (local mode).
2. **Business**: register "Demo Knits" (Textile, knitting, kg), add lighting
   equipment (10 lamps, 0.06 kW, 8 h/day).
3. **Documents**: upload the sample electricity bill (or use *Load Example
   baseline bill*), Extract → review every field (evidence + review status
   shown) → adjust if needed → **Confirm & Calculate**. Repeat for the
   current-period bill. Duplicate uploads and unconfirmed saves are rejected.
4. **Carbon Accounting**: totals by scope with CO2/CO2e labels, factor
   sources/formulas per row, blocked items explained; filters by period/scope.
5. **Industrial Intelligence**: latest consumption, change vs previous,
   matched production (save 400 kg per period) → intensity 4.5 kWh/kg in the
   example; data-coverage and own-baseline states shown honestly. The steel
   demonstration panels remain clearly labelled as steel/http replay.
6. **Recommendations**: tariff/equipment/hours pre-filled from your records
   with provenance; supply evaluation inputs (new lamp watts, investment) →
   LED estimate appears (estimates labelled, never "measured").
7. **Investment Optimizer**: run within budget; selected combination and
   exclusions with reasons are shown; save the plan.
8. **Implementation Tracking**: record the investment (in-progress →
   implemented with date, cost, confirmation, evidence references).
9. **Carbon Passport**: retrieve linked evidence (baseline before
   implementation, current after) → Generate passport → **Download PDF**
   (valid, paginated, not a certificate).
10. **Green Finance**: run the checklist; completeness reflects your actual
    records (passport, bills, production, plan) with missing items and next
    steps — presented as documentation readiness, never loan probability.

## Sample documents

Generated on demand by the app's example endpoints
(`GET /api/examples/{business}/document/{period}`) and by
`tools/make_test_documents.py` for tests. They are watermarked TEST/DEMO and
are never used as model training data.

## Known limitations to call out during the demo

- Monthly business forecasting is `insufficient_data` by design (no textile
  model exists); the steel panels are a separate-domain demonstration.
- Scope 3 material/freight factors are unavailable in the reference pack and
  stay blocked; litre-based fuel entry needs verified density.
- Passport/finance outputs are unadjusted comparisons and internal readiness
  guidance — not independent verification or credit decisions.

## Recovery instructions

- **Lost session**: sign in again; data is server-side per account.
- **Wrong confirmation recorded**: correct the activity quantity on Carbon
  Accounting (history is retained) or reset the Guided Example (archives the
  old example workspace; real records are never deleted).
- **Database concern**: stop the backend, take/verify a backup with
  `python -m tools.backup_db`, restore with `python -m tools.restore_db`
  (see `docs/SETUP.md` → Production).
- **Ollama/TinyLlama unavailable**: extraction falls back to local rules/OCR
  and manual entry; nothing breaks.
