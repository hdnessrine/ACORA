# ACORA — final verification matrix
Status: **PASS** = verified by executing it · **PARTIAL** = part verified · **BLOCKED** = needs an external dependency ·
**NOT TESTED** = implemented but not verified · **NOT IMPLEMENTED**.
Run on 2026-12-05, Windows 11, Python 3.14. Evidence = the command/test named; reproduce with `python -m pytest tests -q`.

## Summary
**192 automated tests pass; coverage of backend/utils/database = 96 %** (`pytest --cov`). Uncovered: the live streaming call to
Claude inside `ai_engine.py` (verified only by live runs below). Live runs used the real Claude, real Tesseract, real
database, real PDFs/images, driven through the real Streamlit app.

| Area | Expected | Actual result | Evidence | Status |
|---|---|---|---|---|
| PDF requirements F1–F6 (MUST) | all implemented | request intake, understanding, document check, extraction, prepared file + drafted reply, approval gate | test_requests, test_classifier, test_extraction, test_pipeline, test_approval; `docs/REQUIREMENTS_TRACEABILITY.md` | PASS |
| F7–F12 (SHOULD/COULD) | implemented | missing-doc loop, status tracking, explanation view, batch + priorities, CSV export, FR/AR/EN | test_reply_priority_export, test_ui_smoke | PASS (CSV only, no .xlsx) |
| Non-negotiable: confidentiality | protected, fictitious | no keys in repo (scanned by test), Claude tool-less, local OCR, firm isolation, no content in audit | test_security (13), live injection tests | PASS — with the stated limit that Claude (Anthropic) sees request/extracted text |
| Non-negotiable: human validation | visible approval, agent never acts alone | pipeline ends at *Pending review*; approvals/reply release backend-enforced, immutable, audited | test_approval (29), UI flows in test_ui_smoke | PASS |
| Traceability | every action logged | audit events for all steps + Audit log page | test_security, test_approval | PASS |
| Reliability (bad/missing docs) | flag, don't guess | corrupt/blank/password/garbled/OCR-down/AI-down/invalid-JSON all handled | test_documents (19), test_classifier (20), test_extraction (18) | PASS |
| Frontend | all screens functional | every page, filter, search, sort, tab, form exercised headlessly; 8 screens reviewed in real Chrome (found and fixed a sidebar contrast bug) | test_ui_smoke (7) + screenshots | PASS (not reviewed at tablet/phone widths) |
| Backend | all services functional | see tests above | pytest | PASS |
| Database | correct operations | FKs, unique/check constraints, additive migration + schema version, race-safe transitions, persistence across restarts | test_approval (init_db, race, constraints) | PASS |
| Authentication | secure | **no real authentication** (demo identity selector); authorization enforced in backend | test_security | PARTIAL — authN NOT IMPLEMENTED by design for the MVP |
| Integrations: Claude | works, failures reported | live calls on every demo case; timeouts/invalid output handled | live runs; test_ai_engine_and_demo | PASS |
| Integrations: Tesseract OCR | fra+ara works | real OCR tests incl. resolution regression | test_tesseract_real (12) | PASS (Arabic has occasional character errors) |
| Integrations: SMTP | delivers, failures reported | delivered to a local test server; refused on failure and header injection | test_approval (4 SMTP tests) | PARTIAL — not tested against a real mail provider |
| Integrations: email **receiving** | n/a | simulated inbox only | — | NOT IMPLEMENTED (out of MVP scope) |
| Responsive design | desktop, tablet, phone | desktop only reviewed | screenshots at 1400 px | NOT TESTED (tablet/phone) |
| Real-world workflows | end to end | demo inbox: 5 requests, 65 s, outcomes as scripted (verified / error / 2× requires correction / needs human review) | live demo run 2026-12-05 | PASS (synthetic data) |
| Security testing | no common weaknesses | upload spoofing/traversal/active-content, injection (message + document), CSV formula injection, header injection, role/firm isolation, rate limit | test_security, test_reply_priority_export, test_approval | PASS (no external penetration test) |
| Performance | acceptable | 1,000 requests: list 18 ms, dashboard 15 ms, search 5 ms, ranking 551 ms, CSV export 2.2 s; duplicate scan vs 5,000 docs 112 ms | test_performance (`-s`) | PASS (single user; Claude calls dominate: ~13 s per request) |
| Deployment | runs for another developer | `start.bat`, `requirements.txt`, `.env.example`; **not deployed anywhere** | README steps run on this machine | PARTIAL — clean-machine install NOT TESTED |
| Pitch deck / backup video | delivered | deck PDF generated (`docs/ACORA_pitch.pdf`); **backup video not recorded** | — | PARTIAL |
| Usability for a non-technical accountant | easy | **no user testing** | — | NOT TESTED |

## Bugs found by testing and fixed (all retested)
Sidebar white-on-white text · Arabic PDF text layer extracts garbage (now re-read by OCR) · "verify against the original" note lost for AI-read scans · corrupt PNG
accepted · "S.A." vs "SA" supplier duplicates missed · supplier+date+total counted as one weak signal · stale analysis after
late documents · request stuck in "requires correction" · AI translated document names (guard rejected) · Tesseract
silently dropping a line at 150 dpi (preprocessing added) · "No draft yet" after sending · duplicate redraft after send.

## Not done / remaining risks
Real authentication; real mailbox; clean-machine install test; tablet/phone layouts; user study; real-data accuracy
measurement; backup video; `datetime.utcnow()` deprecation warnings (cosmetic); in-memory rate limiter resets on restart.

## Efficiency audit (measured 2026-12-05, one clean invoice, real Claude)
| Item | Result |
|---|---|
| Claude calls per request | 3 (understand, extract, draft reply). Re-running an unchanged request makes **0** calls (cached results) |
| Input tokens per call | **~1,000–1,300** after the fix (was ~23,000: the model was receiving the Claude Code tool definitions) |
| Time per request | ~13 s (sequential) |
| Cost per request (SDK-reported, API-list-price equivalent) | ~$0.024 after the fix (≈$0.05 before) |
| Correction | `allowed_tools=[]` did **not** remove tools; `tools=[]` does. Proven: asked to read a local file, the model answers "NO TOOLS". A test now pins the setting |
| Further savings identified, not yet done | template instead of AI for the plain "we received your documents" reply (−1 call on clean files) · run requests in parallel (≈3–5× faster batches) · cheaper model for classification · reuse extraction for byte-identical files |
