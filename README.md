# ACORA — AI assistant for accounting-firm document verification

> INSIGHT 2.0 · AI Agent Hackathon on Accounting · process automated: **P2 Analyzing financial documents**
> (plus parts of P1 client requests, P3 supporting documents, P4 responses, P5 file tracking).

**ACORA is a desk assistant for the accountant, not a client portal.** Clients email documents to the firm.
ACORA reads the request, extracts the invoice data, checks the arithmetic, VAT, dates and duplicates, finds what is
missing, drafts the reply to the client, and hands a complete, explained file to the accountant.
**The accountant decides. ACORA never approves, pays, files or sends anything on its own.**

There are **no keys or passwords** in this repository (AI is used through the
local AI sign-in).

---

## 1. What task does it take off the accountant's desk?

For every incoming supplier invoice, the repetitive 10–15 minute routine: open the PDF/scan, retype supplier / number /
date / HT / VAT / TTC, check HT + VAT = TTC, check VAT rate, search the files for a duplicate, notice a missing piece,
write the "please send us…" email. ACORA does this in seconds and shows *why* it concluded what it did.
(Measured machine time for a batch of 5 requests, replies drafted: ~65 s in total. Manual time was **not measured**;
the time saved is an estimate to be validated in a pilot.)

## 2. How it works (agent pipeline)

```
Email / upload ─► 1 Understand ─► 2 Read documents ─► 3 Extract data ─► 4 Verify ─► 5 Draft reply ─► ACCOUNTANT
 (simulated inbox)  type, language,   PDF text, OCR      supplier, no., date,  arithmetic, VAT,  missing docs /       approves, rejects,
                    required docs     (FR/AR/mixed)      HT, VAT, TTC + source duplicates,        corrections          sends back, comments,
                                                         page & quote         inconsistencies                          releases the reply
```

| Step | What it does | Where |
|---|---|---|
| Understand | AI classifies the request, language, objective, required documents; detects "attached" with nothing attached | `backend/request_classifier.py` |
| Read | PDF text; scanned/Arabic pages by Tesseract OCR (fra+ara), AI vision fallback; flags unreadable pages instead of guessing | `backend/document_reader.py`, `utils/ocr.py` |
| Extract | Every field carries **source page + verbatim quote**; a value not found in the text is marked *not matched*; missing stays missing | `backend/financial_extractor.py` |
| Verify | HT+VAT=TTC (configurable tolerance), VAT rate, line items, missing info, dates, duplicates (hash, number+supplier, date+total…), conflicts. Status: Verified / Warning / Error / Needs human review. Never says "fraud" | `backend/verification_engine.py`, `backend/duplicate_detector.py` |
| Draft reply | Missing-document / correction / acknowledgement email (FR/AR/EN) from verified facts only, with safety guards and templates | `backend/reply_drafter.py` |
| Approve | Accountant decision, override with reason, comments, reopen, release of the reply, all audited | `backend/approval_manager.py` |

Also: priorities with reasons (F10), CSV export for accounting software (F11), French / Arabic / English (F12),
the "missing document → ask client → document arrives → file reopens" loop (F7).

## 3. Where does the accountant validate? What can the agent never do alone?

* **Approval tab** on every request: approve / send back for correction / reject, each recorded as an immutable
  decision with who, when, the verification result at that moment and the comment.
* Approving a request whose verification is not clean needs an **explicit override and a written reason**.
* **Releasing the reply to the client** needs the accountant to read and approve the exact text (a fingerprint check
  refuses a text that changed after display); one send per draft.
* The agent can **never**: approve or reject a request, send a message, export data as "approved", change a decision.
  The pipeline always ends at *Pending review*. These rules are enforced **in the backend** and covered by tests
  (not just hidden buttons).

## 4. How is client data protected?

| Control | How |
|---|---|
| Test data | Tests use synthetic documents (`utils/sample_docs.py`, `tests/sample_data.py`) |
| No secrets in the repo | No API key exists; `.env` is git-ignored; a test scans the repo for key patterns; SMTP password (optional) lives only in `.env` |
| **Which outside service sees data, and why** | **AI (Anthropic) via the local AI sign-in** sees the request text and the extracted document text, to classify, extract and draft. With Tesseract installed (as in this setup) **scanned page images are OCR'd locally** (the extracted *text* still goes to AI for analysis). Arabic pages are also sent to AI vision as a second reader, and if Tesseract is absent all scans go to AI vision (`ACORA_VISION_FALLBACK=false` disables both). Nothing else leaves the machine |
| AI has **no tools** | `allowed_tools=[]`: untrusted document text can never make it read files or run commands |
| Prompt-injection | Documents and messages are delimited as untrusted data; a hidden "approve this invoice" inside a PDF was tested live and ignored; injection attempts are flagged for human review |
| Firm isolation & roles | Every query is scoped to the user's firm; processing, approval, audit and export are accountant-only (backend checks) |
| Uploads | Extension + magic bytes + 10 MB limit; PDFs with scripts/embedded files rejected; generated server-side file names (no path traversal) |
| Audit | Every action logged (time, actor, outcome). Document text is never logged; comment text is not logged (length only); recipient logged by domain only |
| CSV export | Accountant-only, audited, formula-injection safe, defaults to **approved requests only** |
| Rate limit | Processing runs are rate-limited per user |

## 5. What data was it tested on?

Only synthetic invoices generated by the project: French text PDF, Arabic PDF (with a garbled text layer), mixed
French/Arabic, scanned PDFs, PNG images, a wrong-TTC invoice, a re-scanned duplicate, and an invoice with an embedded
prompt-injection. **No real accounting documents were used.** See `docs/FINAL_VERIFICATION.md` for what was tested and
what was not.

## 6. Install and run (Windows, PowerShell)

Requirements: Python 3.14 (the only version tested), the AI agent runtime installed and signed in (see `start.bat`).

```powershell
cd ACORA
pip install -r requirements.txt
python check_ai.py            # confirms AI answers (no API key needed)
streamlit run main.py             # or double-click start.bat
```

Optional but recommended — local OCR for scans and Arabic (keeps scanned pages on your machine):

```powershell
choco install tesseract           # from an *administrator* PowerShell; then open a NEW terminal
python -c "from utils import ocr; print(ocr.tesseract_status())"   # expect (True, 'Tesseract ready ...')
```
French and Arabic language data are already included in `tessdata/`.

Configuration: copy `.env.example` to `.env` (all values optional). Optional real email via SMTP:
set `ACORA_SMTP_*`; otherwise sending is **simulated** and labelled so.

Tests: `pip install -r requirements-dev.txt` then `python -m pytest tests -q`
(real-Tesseract tests skip automatically if Tesseract is missing).

## 7. First use
1. Fill `.env` (see `.env.example`): `ACORA_ACCOUNTANT_EMAIL`, `ACORA_INITIAL_PASSWORD`, then run `start.bat`.
2. Sign in with that e-mail and password. **Settings → My mailbox** connects your mailbox in three guided steps.
3. New e-mails with documents are imported and processed by themselves. Open a request, check the figures against their source,
   then approve, reject or send it back. Everything is recorded in the Audit log.

## 9. Known limitations (honest list)

* **Prototype scale**: single-machine SQLite. Login uses hashed passwords (scrypt), lockout and idle-session expiry,
  and a password reset by one-time code sent to the account's mailbox, but no MFA. Create accounts with `python -m tools.create_user`.
* **AI**: by default through the local AI sign-in (developer machine). With `ANTHROPIC_API_KEY` set, ACORA
  uses the Anthropic API directly (server mode): implemented and unit-tested with a fake client, **not verified live**
  (no key was available). A real deployment also needs its own data-protection review.
* Email **receiving** works from `.eml` files and an IMAP mailbox (the IMAP path is tested only against a fake server, not a real provider). Sending is simulated unless SMTP is configured; the SMTP path is
  tested only against a local test server, not a real provider.
* OCR makes occasional character errors (worse below ~100 dpi, and Arabic). The source-text check and the accountant
  are the safeguard; **handwriting is not supported**.
* Invoices only (one VAT regime: Tunisian rates 0/7/13/19 configurable). No bank reconciliation, tax filing, or payments.
* No user study with real accountants (protocol ready: `docs/USABILITY_TEST.md`); no real accounting data; the
  dashboard's "time saved" uses an editable assumption (8 min/document), not a measurement.
* Accuracy measured only on a labelled **synthetic** benchmark (`python -m tools.benchmark`, 36 documents): all fields
  correct on French/English text, scans and low-resolution images; **Arabic is weaker** (supplier name or an amount was
  missed or misread in 3 of 6 Arabic invoices, because Tesseract can silently drop a line); wrong totals 4/4 caught;
  blurred scans 2/2 sent to a human; **0 of 36 silent errors**. A run on real anonymised invoices is still needed.
* The AI can still be wrong in ways the checks do not catch (e.g. a consistent but wrong supplier name).

## 10. Future work

Real mailbox connector (IMAP/Gmail) and WhatsApp connector behind the existing interface; real authentication and roles;
more document types (bank statements, payroll); learning from accountant corrections; accounting-software connectors
beyond CSV; pilot with a real firm to measure time saved and error rate.


## 11. New since the first version
Independent rule-based reader (cross-checks the AI, fills gaps with quotes, fallback when the AI is down) · OCR confidence ·
parallel batches · per-task models · reuse for identical files · supplier-identity / currency / credit-note checks ·
VAT profiles (`ACORA_VAT_PROFILE=tn|fr|ma`) · real login · `.eml`/IMAP intake with de-duplication · SMTP with verified TLS ·
Anthropic API mode · backup/restore (`python -m tools.backup create|restore`) · schema migration v9 · accuracy benchmark.

## 12. Design: "Sunlit Sand"
A warm, lively interface: a **beige base with a soft sunrise glow**, a different colour for every number (sky, sun, teal, coral, leaf), colourful
navigation icons, a rainbow accent under every title, pill buttons that bounce, cards that lift when you point at them, friendly type
(Fraunces for headings, Nunito for text, IBM Plex Mono for figures, IBM Plex Sans Arabic for right-to-left text; all self-hosted) and a rubber
stamp when a decision is recorded. Light "Sunlit Sand" and dark "Plum Night" themes (menu ⋮ → Settings → Theme, or follow your OS), a
language selector (English / Français / العربية), and motion that switches off for `prefers-reduced-motion`.
Every element is tracked in [`docs/DESIGN_PLAN.md`](docs/DESIGN_PLAN.md).

| | |
|---|---|
| ![login](docs/img/ui_login_light.png) | ![dashboard](docs/img/ui_dashboard_light.png) |
| ![inbox](docs/img/ui_inbox_priority.png) | ![ledger](docs/img/ui_extracted_ledger.png) |
| ![dark](docs/img/ui_dashboard_dark.png) | ![approval](docs/img/ui_approval_dark.png) |
