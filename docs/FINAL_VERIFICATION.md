# ACORA — final verification matrix
Status: **PASS** = verified by executing it · **PARTIAL** = part verified · **BLOCKED** = needs something outside our reach ·
**NOT TESTED** = implemented, not verified · **NOT IMPLEMENTED**.
Windows 11, Python 3.14. Reproduce: `python -m pytest tests -q` and `python -m tools.benchmark`.

## Summary
* ****249 of 249 automated tests pass in one complete run**** (coverage of `backend`/`utils`/`database`: 95 %; the uncovered part is mostly the live streaming call to Claude, verified by the live runs below). A fresh clone of the pushed repository with a brand-new
  virtual environment passed 244/244 of the tests that existed at that time.
* **Accuracy benchmark** (`python -m tools.benchmark`, 36 labelled **synthetic** documents, real Claude + real Tesseract, 4 in parallel):
  **100 % of fields correct** (supplier, number, date, HT, VAT, TTC) across French/English text PDFs, scans, 100-dpi images,
  Arabic and blurred scans · **24/24** clean invoices verified without false alarm · **4/4** wrong totals caught ·
  **2/2** blurred scans sent to a human · **0/36 silent errors** (never *verified* with a wrong field) ·
  mean agent time 23 s per document (216 s wall time for 36 documents).
  Arabic: all 6 extracted correctly, but **4 of 6 are sent to a human** on purpose (two OCR readers disagreed on a number).
  *This measures the pipeline on layouts we generated ourselves; it is not accuracy on real invoices.*
* Live runs used real Claude, real OCR and the real Streamlit app.

| Area | Expected | Actual result | Evidence | Status |
|---|---|---|---|---|
| PDF requirements F1–F12 | all implemented | all implemented, incl. missing-document loop, priorities, CSV, FR/AR/EN | `docs/REQUIREMENTS_TRACEABILITY.md`, tests | PASS (CSV only, no .xlsx) |
| Confidentiality (non-negotiable) | protected, fictitious | no keys in repo (test scans it), Claude has **no tools** (proved), firm isolation, audit without content, safe uploads | test_security, probe "NO TOOLS" | PASS — with the stated limit that Claude (Anthropic) sees request and extracted text |
| Human validation (non-negotiable) | visible gate, agent never acts alone | pipeline ends at *Pending review*; decisions/reply release backend-enforced, immutable, audited | test_approval (32), test_ui_smoke | PASS |
| Traceability | every action logged | audit events for every step + login events + Audit log page | test_security, test_approval, test_auth | PASS |
| Reliability | bad input and AI outage don't break it | corrupt/blank/garbled/blurred docs flagged; **AI down → rule-based fallback, all flagged for human review** (seen live) | test_documents, test_classifier, test_extraction, benchmark run with AI failures | PASS |
| Authentication | secure login | scrypt hashes, no user enumeration, lockout, idle expiry, audited; demo mode must be disabled in production | test_auth (11), test_ui_smoke | PASS (no MFA / password reset by email) |
| Email intake | real emails in | `.eml` parsing, client matching, Message-ID de-duplication, unsafe attachments skipped, SPF/DKIM-fail flag | test_email_intake (16) | PASS for `.eml`; IMAP **PARTIAL** (tested only against a fake server) |
| Email sending | real delivery | SMTP with verified TLS (STARTTLS/SSL), refuses plain text to remote hosts | test_approval (TLS tests with a throw-away certificate) | PASS against a local test server; **not tested against a real provider** |
| Anthropic API mode (server) | works with a key | implemented, request carries no `tools`; unit-tested with a fake client | test_ai_engine_and_demo | **NOT TESTED live** (no API key available) |
| Frontend | all screens functional | every page/filter/tab/flow exercised; 8 screens reviewed in real Chrome | test_ui_smoke (10), screenshots | PASS |
| Responsive design | desktop, tablet, phone | checked at 768 px and 390 px: no horizontal overflow, cards stack, tabs scroll, approval form usable | Playwright + screenshots | PASS (manual review) |
| Database | correct, upgradable | FKs, constraints, race-safe transitions, WAL for parallel workers, **v8→v9 in-place migration keeps data**, backup/restore with checksums | test_approval, test_migration, test_backup | PASS (SQLite only) |
| OCR | FR + AR | Tesseract multi-scale + confidence; Arabic cross-checked by a second reader; Tesseract alone dropped lines/digits on Arabic (measured) | test_tesseract_real (14), test_documents, benchmark | PASS with limits (Arabic needs the second reader; handwriting unsupported) |
| Performance | acceptable | 1,000 requests: list 18 ms, stats 15 ms, search 5 ms, ranking 0.55 s, CSV 2.2 s; parallel batch 6 requests < 3 s with simulated AI latency | test_performance, test_pipeline | PASS |
| Efficiency | no waste | per call ~1.2 k input tokens (was ~23 k: `tools=[]` fix); 3 calls/request; 0 calls on re-run; plain acknowledgement uses a template (no AI); identical files reuse extraction | measured with the SDK's usage report | PASS |
| Deployment | runs for another developer | **clean clone + new virtualenv: install and full tests OK** | clean-machine run | PASS on Windows with Python 3.14 (not deployed to a server) |
| Pitch deck / video | delivered | deck PDF; backup video recorded from the live app (`docs/ACORA_backup_demo.webm`) | files in `docs/` | PASS (video: see note below) |
| Usability for a non-technical accountant | easy | **no user testing yet**; protocol ready | `docs/USABILITY_TEST.md` | NOT TESTED |
| Accuracy on real invoices | measured | harness ready (`tools.benchmark --folder … --truth …`); **no real data available** | — | BLOCKED (needs anonymised real invoices) |
| Time saved | measured | dashboard shows measured machine time vs an **assumed** 8 min/document (editable); not measured by hand | `impact_stats` | PARTIAL |

## Efficiency audit (measured, one clean invoice, real Claude)
| Item | Result |
|---|---|
| Claude calls per request | 3 (understand, extract, draft reply); **0** when nothing changed; clean files use a template reply (2 calls) |
| Input tokens per call | ~1,000–1,300 (was ~23,000 because the Claude Code tool definitions were being sent) |
| Cost per request (SDK-reported, API-list-price equivalent) | ~$0.024 (≈$0.05 before) |
| Correction | `allowed_tools=[]` did **not** remove tools; `tools=[]` does. Proof: asked to read a local file, the model answers "NO TOOLS"; a test pins the setting |
| Cheaper model for classification | tested (`haiku` alias): agreed on 6/8 test messages and was **not faster** (50 s vs 41 s: wrapper overhead dominates) → default model kept; per-task overrides exist (`ACORA_MODEL_*`) |
| Parallelism | 4 requests at a time; WAL + short transactions, no lock errors in the 36-document run |

## Bugs found by testing/benchmark and fixed (all retested)
Sidebar white-on-white text · Arabic PDF text layer extracts garbage (re-read by OCR) · "verify" note lost for AI-read scans · corrupt PNG accepted ·
"S.A." vs "SA" duplicates missed · supplier+date+total counted as one weak signal · stale analysis after late documents · request stuck in
"requires correction" · AI translated document names (guard rejected) · Tesseract silently dropping a line (preprocessing, then a second reader
for Arabic) · "No draft yet" after sending · duplicate redraft after send · **claim "Claude has no tools" was wrong until `tools=[]`** ·
**AI returning numbers as JSON numbers was rejected, pushing good documents to the fallback** (found by the benchmark) · identical tax-ID /
VAT-regime artefacts in my own test data (the new checks flagged them correctly).

## Not done / remaining risks
* Real accounting data and a real user study (accuracy and time saved on real work are **unmeasured**).
* Real mail provider (SMTP/IMAP) and a real Anthropic API key (code paths tested against fakes/local servers only).
* Arabic is the weakest area: most Arabic invoices go to a human by design; handwriting unsupported.
* MFA, password reset by email, multi-firm administration; SQLite (single machine) — PostgreSQL not added or tested.
* Invoices only (no bank reconciliation, tax filing or payments by design: ACORA never acts financially).
* `datetime.utcnow()` deprecation warnings (cosmetic); in-memory rate limiter resets on restart.
