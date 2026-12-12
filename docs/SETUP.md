# Setup and dependency notes

## Standard installation with registry access

Use Python 3.12 and Node.js. From the project root:

```bat
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend\requirements-test.txt
cd frontend
npm install
npx playwright install chromium
cd ..
start-local.cmd
```

The browser tests use the official Playwright JavaScript API, launched by the Python/pytest automation runner. Python pytest-playwright could not be obtained in this environment; the JavaScript implementation executes actual Chromium actions and produces traces/screenshots.

The existing local environment used CPython 3.12.14, OpenCV 4.12.0, NumPy 2.2.6, SciPy 1.16.2, Playwright 1.62.1 and installed Chromium 152.0.7977.75. SQLAlchemy uses its tested synchronous pure-Python path; the locally available wheel metadata/optional accelerators originate from a different Python version. Registry installation on a fresh machine should obtain matching CPython wheels. No async database/greenlet functionality is required or claimed by the prototype.

## PDF and OCR

PyMuPDF is now installed in `.venv` (1.28.2) and is the active PDF adapter for text extraction and scan rendering:

```bat
.venv\Scripts\python.exe -m pip install "pymupdf>=1.24,<2"
```

If it cannot be installed, the engine automatically falls back to pypdf for digital text and pypdfium2 for rendered pages; that path was the exercised one before PyMuPDF became available. PDF report content checks use PyMuPDF when present and explicitly record the pypdf fallback otherwise.

Default scanned-document OCR on this Windows machine uses the installed Windows English recognizer, invoked locally through Windows Runtime APIs. The only exercised language is English. OpenCV performs grayscale and Otsu preprocessing; source files are never overwritten.

Tesseract can be used by installing the official engine and English tessdata, adding tesseract to PATH or setting TESSERACT_CMD to its executable. Set LOCAL_OCR_ENGINE=tesseract to select it explicitly. Hindi (hin) and Tamil (tam) require their own traineddata; those languages have not been tested here.

The optional pinned PaddleOCR 2.x CPU profile is backend/requirements-ocr-paddle.txt. The official PaddlePaddle 2.6.2 release has CPython 3.12 Windows wheels: https://pypi.org/project/paddlepaddle/2.6.2/. Its NumPy<2 profile should be installed in a separate environment or resolved carefully with the main requirements. Select LOCAL_OCR_ENGINE=paddle only after providing compatible pretrained detection and recognition directories through PADDLE_DET_MODEL_DIR and PADDLE_REC_MODEL_DIR. This adapter has not been runtime-validated because installation failed. Do not represent it as the tested engine. No Paddle or Ollama model downloads are performed by the normal application/demo commands.

## Optional model providers

Gemini: copy backend/.env.example to backend/.env and privately set GEMINI_API_KEY; then restart the backend. Gemini is never called by the automated suite.

Ollama: if an existing server/model is available, set OLLAMA_MODEL to that installed model name and select Local Ollama in the UI. The provider uses http://127.0.0.1:11434 only. No model is installed automatically. Text suggestions are stored separately and are not allowed to replace supported evidence with invented values. Direct local vision support was not configured or tested.

The trainable NLU interfaces are extension points only. A future training manifest must contain real document provenance, permission and actual document labels or entity spans, with supplier/template-separated evaluation. The generated test bills must never be included. The existing steel training pipeline continues to read only its original UCI CSV.

## Isolation and cleanup

The runner terminates only subprocesses it starts. The visible demo keeps its isolated services alive until Chromium closes. It retains reports/databases for inspection and does not delete user data. Test artifacts can be removed manually after review; no cleanup operation touches backend/carbonlens.db, data/data or models.

Configure PLAYWRIGHT_CHROMIUM_EXECUTABLE if a compatible installed Chromium should be used instead of Playwright-managed binaries. All failed browser steps are retained with their screenshot and trace; missing dependencies are reported instead of replaced with fabricated successful outcomes.

## Hardening update (29 November 2026)

- Local English OCR retains grayscale detail, enhances low contrast when needed, and retries 90/180/270 degree rotations when domain text recognition is weak. Digital PDFs still use embedded text first. Original files are preserved.
- Extraction fields carry value, source text/page, method and review status. Missing values remain null. Explicit material item/quantity rows are retained separately across pages. Confirmation and quantity correction histories are retained.
- Upload extensions, size, signatures and MIME agreement are checked. Corrupt image decoding and OCR timeouts return controlled errors.
- Carbon calculations retain append-only snapshots in `calculation_history`; current totals still replace prior emissions for each activity. `/api/emissions/history?business_id=...&activity_id=...` scopes retrieval to the business. Preview calculation no longer writes history.
- Investments support annual maintenance, net savings objectives, lifetime, discount rate, NPV, discounted payback, ROI and conservative exclusion of projects sharing an overlap group. API savings multipliers require a documented scenario basis. Constant annual cash flow, zero salvage, no tax/escalation assumptions are explicit.
- Passports include input SHA-256 and calculation version, production-normalized energy savings, and an explicit interpretation when reduced production does not demonstrate efficiency. PDFs include the interpretation and reproducibility metadata. These are not carbon credits or independently verified reductions.
- Business selection resets page state; recommendation industry/process follow the selected business. Extracted document tariffs can be imported for review. Finance checklist JSON export includes references and unknown requirements.
- Existing steel artifacts are unchanged. Business baseline missing-hours imputation uses training observations only; mixed production units are rejected. Statistical anomaly explanations never diagnose equipment faults. Overlapping recommendation estimates are not automatically summed.
- Mobile layout, keyboard focus, skip navigation, business/demo labels and published-case scenario labels are implemented.

Validation: 35 backend tests plus 15 real Playwright workflows passed (50 total), including isolated SQLite persistence, real rotated/low-contrast OCR, independent optimizer enumeration, PDF inspection, and mobile layout. Production build passed. A separate headed demonstration passed all 15 workflows. Test artifacts include screenshots, traces, console/network logs and reports. Real dataset/model hashes remained unchanged.

Commands from the project root:

```cmd
start-local.cmd
run-tests.cmd
run-demo.cmd
```

The launcher normally uses frontend 5173 and backend 8000. If it detects the older backend without the history endpoint, it preserves that process and starts the update on frontend 5174/backend 8001. It waits for health responses. Explicit overrides: `CARBONLENS_BACKEND_PORT` and `CARBONLENS_FRONTEND_PORT`.

Remaining limitations: local demonstration only, without authenticated tenant authorization. Hindi/Tamil OCR is not verified; Windows language packs are not provisioned. PaddleOCR/PyMuPDF remain unavailable in this environment (Windows OCR, pypdf and PDFium are working alternatives). NLU uses rules, not a custom trained model. Ollama remains optional and untested. Recovery of arbitrary blur/skew and arbitrary invoice tables is not guaranteed. Recommendations still require engineering applicability review; automatic equipment diagnosis is unsupported. Operating-condition-adjusted causal savings, calibrated forecast intervals, comprehensive passport revision workflows and authenticated deployment remain future work. The production-adjusted model has not been trained without adequate real business records. Frontend build still reports a large bundle warning.

## Integrated product workflow (29 November 2026)

The current application connects the five engines through persisted business context. It does not replace the existing accounting, forecasting, anomaly or optimization algorithms.

### User journey

Business profile -> Documents -> Carbon accounting -> My Business Energy Intelligence -> Recommendations -> Investment optimizer -> Implementation tracking -> Proof Passport -> Green finance.

Workflow badges derive from saved backend records, not page visits. Resume opens the first incomplete stage. Financing preparation is available before implementation. Save & Upload Documents registers through the API before changing the active business or navigating. The business selector reloads business-owned records.

### Local document model

Ollama at `http://127.0.0.1:11434` supplies the already installed `tinyllama:latest` model. No model was downloaded. The pipeline is PDF text or Windows English OCR -> schema-constrained TinyLlama text interpretation -> contextual deterministic validation -> user confirmation -> transactional activity and carbon calculation.

TinyLlama runs at temperature 0 with a bounded context, generation limit and local request timeout. Original text and page evidence are retained. Unsupported model fields are rejected. `tinyllama_validated` identifies model-derived critical quantities that passed contextual validation; `local_rules_fallback` explicitly identifies fallback. Per-field providers, accepted/rejected fields and actual model identifier are saved. A number merely appearing in a document does not establish consumption.

Actual local integration tests exercised 1,200 and 2,400 kWh digital bills and a 2,400 kWh scanned image. Some model invoice-number suggestions were rejected; their rule-derived replacements remain explicitly labelled. These functional fixtures do not establish real-world extraction accuracy.

### Connected records

- Business energy summaries reuse confirmed activities, document tariffs/expenditure and matched production. Monthly business forecasts remain unavailable without compatible validated history.
- Industrial AI Model Demonstration runs the saved HistGradientBoosting and IsolationForest artifacts on selectable real held-out UCI observations. It predicts one 15-minute interval ahead. Existing model artifacts and real datasets remain unchanged.
- The existing approximately 38.47% anomaly fraction covers all 34,944 usable observations, not only held-out data. The auto threshold is not a calibrated fault/waste rate. Observed load regime and reactive-energy context are shown for inference results.
- Automatic investigations are persisted against business records. Quantified recommendations use engineering inputs, with known tariffs and lighting inventory prefilled for review. Input hashes mark dependent recommendations stale after source records change. Stale recommendations cannot transfer to optimization.
- Selected eligible recommendations populate investment options automatically. The mathematical optimizer retains budget, dependency, exclusion, overlap and financial constraints. Missing carbon/energy savings stay null rather than becoming zero.
- Implementation records reference saved plans and track status, actual date/cost, installation confirmation, operating changes, evidence and status history. Simulated implementation is restricted to explicit example workspaces.
- Passport prefill requires selected baseline/current periods around the implementation date. Generation retrieves authoritative business records again, preserving document hashes, implementation ID, factor provenance and calculation snapshots. CEA electricity-only results are labelled CO2. Absolute comparisons are not independently verified intervention savings.
- Finance reuses proposed plans, existing evidence and saved checklist inputs. A completed passport is not required to prepare financing. Checklist export contains actual computed readiness and source/unknown requirements.

### Guided Example

Overview -> Explore a Guided Example creates an isolated, explicitly labelled EXAMPLE business. Example bills are generated as input documents and processed by the real OCR/text, TinyLlama, validation and carbon engines. Fill Example controls supply editable production, lighting, budget, simulated implementation and documentation assumptions. Results are never precomputed.

Reset archives the old example workspace and creates a fresh example; it does not delete real records. Example workspaces are explicitly prohibited from baseline model training. Steel-model inference remains a separate real-data demonstration.

### Validation and launch

Full regression report: `test-artifacts/run-/20261129-212249-6f5cf5/report.md`.

Actual results: 43 backend tests, 20 Playwright workflows, and one real isolated-backend restart persistence check: **64 passed, zero failed**. Reports include browser screenshots, traces, console/network diagnostics and PDF inspections. The restart check compares business identifiers, profile data and record-derived workflow progress before and after restarting the same SQLite database. Production build passed; the existing bundle-size warning remains.

Commands remain `start-local.cmd`, `run-tests.cmd`, and `run-demo.cmd`. The demo opens visible Chromium, executes the integrated example and leaves its final dashboard open until the window closes. Tests use isolated SQLite/upload directories and prohibit external extraction. Startup checks SQLite, backend/frontend health, Ollama/TinyLlama and saved industrial artifact availability. Older servers are preserved; the launcher prints the available port pair. The current updated local workspace is at frontend 5175 / API 8002.

Compatible saved-model inference uses the installed scikit-learn environment. If the main venv lacks it, this machine uses the existing Python 3.13 runtime through `tools/local_runtime.py`. Set `CARBONLENS_ML_PYTHON` for a different compatible runtime; normal installations with scikit-learn in the venv use it directly. No training runs at startup or during demonstration inference.

Remaining limits: local unauthenticated demonstration only; field-level extraction remains fallible and requires review; real business monthly forecasting is not fabricated from sparse bills; fuel quantities in litres still require verified density/conversion data; material/freight factors absent from the supplied pack remain blocked. Green-finance criteria are preliminary reference records and require provider verification. Passport results are comparisons, not certified credits or independently verified causal savings. Arbitrary overlapping savings without identified groups still require engineering review. Portable deployment and authenticated commercial operation are separate work.

## Production deployment (Phase 5)

Authentication is **off by default** for local development/tests (anonymous
single-user mode). For any public deployment you must enable it; the server
refuses to boot in production mode with unsafe settings:

```ini
# backend/.env  (never commit)
APP_ENV=production
CARBONLENS_REQUIRE_AUTH=true
CARBONLENS_COOKIE_SECURE=true
CORS_ORIGINS=https://your-domain.example
CARBONLENS_SESSION_TTL_DAYS=7
# CARBONLENS_CLAIM_CODE=  # only if legacy businesses must be claimed
```

With the prepared container artifacts (single worker; persistent `/data`
volume for the SQLite database and uploads; backend also serves the built
frontend so cookies stay first-party):

```bash
docker compose up -d --build
curl https://your-domain.example/api/health
```

Backups (stop-the-world not required; uses SQLite's online backup API, then
copy off-box):

```bat
.venv\Scripts\python.exe -m tools.backup_db
.venv\Scripts\python.exe -m tools.restore_db --from backups\carbonlens-YYYYMMDD-HHMMSS.db --to backend\carbonlens.db --force
```

Existing records are preserved by the additive schema migration
(new `users`/`auth_sessions` tables, nullable `businesses.owner_user_id`);
legacy businesses stay unclaimed/invisible until claimed with
`CARBONLENS_CLAIM_CODE`. Full decision, host comparison and go-live
checklist: `docs/PHASE_5_DEPLOYMENT_DECISION.md`. Security findings:
`docs/PHASE_5_SECURITY_REPORT.md`. The application was **not** publicly
deployed as part of Phase 5 (awaiting operator approval/hosting).
