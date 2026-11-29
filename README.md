## Integrated local MVP (v0.3)

Start with `start-local.cmd`, run the isolated regression suite with `run-tests.cmd`, or watch the actual Guided Example with `run-demo.cmd`. The launcher prints the active URL; the current workspace is running at http://127.0.0.1:5175 (API 8002), preserving older servers.

The app now connects saved business records, local TinyLlama extraction, automatic carbon calculations, numerical business energy analysis, persisted recommendations, investment optimization, implementation tracking, linked passports and financing preparation. Overview offers **My Business** and **Explore a Guided Example**. Example inputs are labelled, editable and excluded from ML training.

Final executed verification: **64 passed, zero failed** (43 backend tests, 20 real headed Playwright workflows, one backend restart persistence check). Actual TinyLlama inference, Windows English OCR, saved UCI steel-model inference, PDF output and finance export were exercised. Build passed. See `test-artifacts/run-/20261129-212249-6f5cf5/report.md` and [setup and limitations](docs/SETUP.md).

TinyLlama requires the already installed Ollama model for LLM interpretation. Explicitly labelled rules/manual fallback remains available. Business forecasts are not invented from sparse monthly bills; steel predictions remain a separate 15-minute demonstration. Unsupported fuel-volume and Scope 3 factors remain blocked. Local use only; no authenticated commercial deployment is claimed.

﻿# CarbonLens MSME

Functional local hackathon prototype, continued from the existing implementation. Existing business data, reference datasets and saved UCI models are preserved. No Gemini key is required for the default document workflow.

## Windows commands

From this folder:

```bat
start-local.cmd
run-tests.cmd
run-demo.cmd
```

- Application: http://127.0.0.1:5173
- API documentation: http://127.0.0.1:8000/docs
- `run-tests.cmd` runs backend tests and real headless Chromium workflows.
- `run-demo.cmd` opens visible Chromium, fills forms and runs the actual engines. It leaves the final dashboard open. Close the demo Chromium window to stop only the isolated demo services.
- `run-tests.cmd --demo` runs a headless demonstration.
- `run-tests.cmd --browser-only` reruns browser workflows without retraining or rerunning backend tests.

The commands use `.venv/Scripts/python.exe`. This machine uses Python 3.12.14. Available dependencies were copied into the project venv when registry installs failed; the disabled offline path file is retained only as installation history. The active application no longer depends on other projects' Python package folders. Playwright and its core package are in frontend/node_modules; the runner uses the installed Chromium executable, or PLAYWRIGHT_CHROMIUM_EXECUTABLE, or Playwright's managed browser.

## Local document intelligence

Default pipeline: embedded PDF text first, image preprocessing, local CPU OCR for scans, deterministic industrial NLU rules, shared Pydantic validation, review/correction, SQLite persistence and accounting.

- PyMuPDF is the preferred PDF adapter. It could not be installed in this environment. The exercised digital-PDF fallback is pypdf; scanned PDFs render using PDFium.
- Scanned images and PDFs have actually been exercised using OpenCV and Windows English OCR. PaddleOCR and Tesseract adapters are included but were not exercised here.
- English is the only tested language. Hindi/Tamil request codes exist but need compatible installed language/model packs; no multilingual accuracy claim is made.
- Rules support electricity bills, diesel receipts, petrol receipts, LPG invoices, raw-material invoices and production records. Electricity has full digital/scanned integration coverage; other document classifications have rule tests. Production confirmation stores production records without inventing electricity consumption.
- Source text, page/word geometry where available, field-level evidence, provider and deterministic coverage indicators are retained in raw_extraction. Missing or ambiguous values stay null. Meter readings and monetary amounts are not used as electricity consumption.
- No custom NLU model was trained: no adequate labelled real document corpus was supplied. Protocols for future classification/NER are in backend/engines/nlu_models.py. TEST/DEMO fixtures are never model training input.
- Optional Ollama uses a preinstalled model specified by OLLAMA_MODEL and localhost only. Suggestions are retained separately; rule-supported fields remain authoritative. No models are downloaded. No local vision model was available or exercised.
- Gemini remains an explicit optional provider using the original REST integration. Set GEMINI_API_KEY privately in backend/.env if wanted. Never add keys to source or frontend settings.

For production records, correct the quantity and unit in the document review panel before confirmation. Existing production for the same business/month is protected against accidental overwrite. For electricity, review the line items, confirm, and inspect the persisted formula and published factor source. Later quantity corrections are available on Carbon accounting; original extracted evidence is retained.

## Isolated automation and results

Every run creates a unique directory under `test-artifacts/run-/` or `test-artifacts/demo-/`, with its own SQLite database, uploads, generated TEST/DEMO documents and Vite cache. No user records are created/deleted by the suite. Separate free loopback ports avoid changing the normal application. External extraction is disabled and browser requests to non-local hosts are blocked.

`test-artifacts/latest.json` points to the latest report. Each run saves:

- report.md and report.json: expected/actual outcomes, PASS/FAIL/BLOCKED, timings, screenshot and trace paths.
- backend-results.json and browser-results.json.
- screenshots/: actual browser captures of each stage and each budget/objective combination.
- browser-trace.zip and browser-errors.json: inspect with `frontend/node_modules/playwright/cli.js show-trace PATH` using Node.
- passport.pdf, passport.json and pdf-inspection.json: actual browser download and independently checked contents.
- backend.log and frontend.log.

Functional counts and dependency checks are separate. The latest complete regression at implementation time passed 22 backend tests and 14 browser workflows (36 total), with zero functional failures. PyMuPDF and PaddleOCR installation checks are BLOCKED, with exercised fallbacks documented above. Hash checks confirm the original UCI dataset and saved model artifacts remain unchanged.

The six optimizer combinations are independently checked by exhaustive enumeration. Displayed carbon and textile intensity are checked against independent arithmetic/reference inputs. Browser tests capture actual responses caused by UI actions; API-only requests are not substituted for form submission.

## One-time setup on another machine

See docs/SETUP.md. A working default can use Windows English OCR or a separately installed Tesseract engine. No GPU, external LLM credential or large model is required. The waste marketplace remains postponed.

# carbonlens
