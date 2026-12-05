# ACORA — Requirements traceability matrix
Source: INSIGHT 2.0 mission file (PDF) + master prompt. Updated after the 'missing items' pass (192 automated tests executed and passing (96 % coverage); UI reviewed in real Chrome).
Status: **PASS** = verified by executing a test/run · **NOT TESTED** = implemented, not verified · **NOT IMPLEMENTED** · **BLOCKED** = external dependency.

Scope decision: ACORA is an **accountant-only** tool. Clients send documents by email to the firm; the inbox simulates the firm's mailbox (no client portal, no client login). Process automated: **P2 Analyzing financial documents** (+ parts of P1, P3, P4, P5).

| ID | Requirement (PDF) | Priority | Implementation | Depends on | Tests | Status |
|---|---|---|---|---|---|---|
| F1 | Receive client requests (simulated inbox/form) | MUST | `request_service.create_request`, `frontend/inbox.py`, demo inbox | DB | test_requests (create, invalid file, stats), headless UI run | PASS |
| F2 | Understand request type and need | MUST | `request_classifier`, `analysis_service` (Claude, Pydantic-validated) | Claude SDK | test_classifier (18) + live Claude on 4 requests + live injection test | PASS |
| F3 | Identify required documents; check present/valid | MUST | AI required docs; missing = none attached; read status + grounding + arithmetic validity (`verification_engine`) | F2, F4 | test_classifier, test_documents, test_verification, test_pipeline + live Claude runs | PASS |
| F4 | Extract data (supplier, date, amounts, VAT) | MUST | `financial_extractor`: every field has source page + verbatim quote, grounded check, missing stays missing | document_reader | test_extraction (14) + live Claude on FR text PDF, AR PDF, scanned PDF | PASS |
| F5 | Draft response / prepare file for accountant | MUST | file prepared (understanding + data + verification + `pending_review`); client reply drafted by `reply_drafter` from verified facts only, with safety guards and FR/AR/EN templates; accountant can edit | verification | test_reply_priority_export (drafts, guards, edit) + live Claude drafts in AR/FR/EN | PASS (reply is a draft; sending needs approval = Hour 8) |
| F6 | Every sensitive action approved by accountant before executed/sent | MUST | `approval_manager`: decisions + reply release enforced in the backend, immutable `approval_records`, override with reason, exact-text fingerprint, one send per draft, race-safe status change | DB | test_approval (25) + real UI run (approve/override/reject/comment/send) | PASS |
| F7 | Ask client for missing documents; update when they arrive | SHOULD | draft + accountant-approved release (simulated outbox) + reopen loop on new documents | F5, F6 | test_f7_loop, test_approval reply tests | PASS (release is SIMULATED: no real email connector) |
| F8 | Show status of each file | SHOULD | statuses + dashboard + inbox badges | DB | stats test | PASS (workflow statuses beyond "processing" come in Hour 8) |
| F9 | Show why (extracted data + documents used) | SHOULD | Extracted data tab (value, page, quote, match check), Extracted text tab, Verification tab with reasons | F4 | headless UI run on 5 requests | PASS (not visually reviewed in a browser) |
| F10 | Several requests + priorities | COULD | batch processing + explainable priority (High/Medium/Low with reason, stale-file escalation) and priority sort in Inbox | — | test_priority_rules, test_process_all | PASS |
| F11 | Export CSV/Excel | COULD | `export_csv` (accountant-only, audited, formula-injection safe, UTF-8 BOM for Excel) + download button | F4 | test_csv_* (3) | PASS (CSV only; no .xlsx) |
| F12 | French, Arabic, English | COULD | AI language detection; OCR/vision FR+AR; UI in English | — | live FR/AR tests | PASS (reading/classification) |
| NF1 | Confidentiality: fictitious data, no keys, say which services see data | MUST | no API key exists; synthetic data only; document pages go to Claude vision only if Tesseract absent (`ACORA_VISION_FALLBACK`) | — | review of repo; .gitignore | PASS (to be re-audited at the end) |
| NF2 | Human validation, visible approval step | MUST | Accountant approval tab; ACORA never approves; pipeline ends at pending_review | F6 | test_pipeline_never_approves_by_itself + test_approval | PASS |
| NF3 | Traceability: every action logged (time, input, result) | MUST | audit events for every step incl. decisions, overrides, comments (length only), reply release (domain only), reopen; Audit log page | DB | test_security, test_approval | PASS |
| NF4 | Reliability: bad/unreadable docs don't break; flag instead of guess | MUST | reader returns failed/needs_review, never invents | — | corrupt/blank/garbled/password/OCR-down tests | PASS |
| NF5 | Usability for non-technical accountant | MUST | Streamlit UI; real-Chrome screenshots of dashboard, inbox, request page, extracted data, client reply reviewed; sidebar contrast bug found and fixed | — | Playwright + Chrome screenshots (manual review); **no user testing with real accountants** | PARTIAL |
| SEC | File validation, firm isolation, role checks, injection resistance, rate limit, no secrets | MUST | `file_validator` (ext+magic+size+active-content), `security.py` (firm scoping, accountant role, RateLimiter), tools-free Claude, grounding | — | test_security (17) + live injection tests (message and document) | PASS |
| AUTH | Real authentication for accountants | SHOULD (production) | `backend/auth.py` scrypt, lockout, idle expiry, audited | — | test_auth (11), test_ui_smoke | PASS (no MFA) |
| MAIL-IN | Receive client requests by real email | MUST (F1: email) | `backend/mail_intake.py`: .eml parsing, client matching, de-duplication, IMAP connector | — | test_email_intake (16) | PASS for .eml; IMAP PARTIAL (fake server only) |
| ACC | Accuracy of extraction | MUST (criterion 3) | `tools/benchmark.py` | — | 36 synthetic documents: 100 % fields, 0 silent errors | PARTIAL: real-data accuracy BLOCKED (no real invoices) |
| DEL | README, source, pitch PDF, backup video | MUST | `README.md`, source tree, `docs/ACORA_pitch.pdf` (8 slides), architecture, demo script, final verification; backup video recorded from the live app; repository pushed to GitHub | — | — | PARTIAL |

## Known gaps / blocked
- **Tesseract OCR**: installed and verified (Tesseract 5.5 + project-local `tessdata/` with `fra` and `ara`). 4 real-OCR tests run (they skip automatically on machines without Tesseract). Known limit: OCR makes small Arabic errors (e.g. one word misread, reversed date digits); the grounding check and human review are the safeguard. With Tesseract present, scans no longer go to Claude vision.
- Visual check done in Chrome for 5 screens; remaining screens (audit log, new-request form, add-documents) not screenshot-reviewed.
