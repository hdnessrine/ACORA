# Coverage of the specification (`donnees.txt`)
✅ implemented and checked · ◐ implemented with a stated limit · ⬜ not done. "Checked" = executed at least once (tests or a live run); the
test files for the newest modules are still to be written (listed at the end).

| Specification | Status | Where / how |
|---|---|---|
| **M1** requests by e-mail or form, understand type, needs, documents, prioritise | ✅ | `.eml`/IMAP/drop folder/upload form, `request_classifier`, priorities with reasons |
| **M2** import purchase **and sales** invoices | ✅ | direction purchase/sale relative to the client, customer name, check "addressed to another company" |
| **M2** import **bank statements** | ✅ | `bank_statement.py`: balances, transactions with quotes, balance check, payment matching (live: "transaction 1 settles invoice F-2026-0142") |
| **M2** OCR, supplier/customer/dates/HT/VAT/TTC | ✅ | Tesseract + vision second reader for Arabic, fields grounded in the text |
| **M2** interpret and classify invoices | ✅ | document type, direction, expense category (labelled "AI interpretation") |
| **M2** duplicates, presence and legibility | ✅ | hash + number/supplier/date/total signals; read quality and OCR confidence |
| **M3** automatic data entry, organised data, prepare for accounting software | ✅ | draft **journal entries** (Dr/Cr, balanced, configurable chart of accounts, never posted) |
| **M3** export Excel or CSV | ✅ | invoices CSV, journal CSV, Excel workbook (Invoices + Journal entries) |
| **M4** coherence, anomalies, amounts and VAT, missing/incorrect documents, prepare for validation | ✅ | verification engine (arithmetic, VAT profiles, dates, duplicates, identity, parties, statements) |
| **M5** create and organise client files, track state, missing documents, auto update, history | ✅ | **Client files** page: create client, per-client state (in progress / waiting for documents / waiting for validation / done), missing documents, history |
| **M6** automatic replies, personalised messages, prepared documents, validation before sending | ✅ | AI/template drafts FR/AR/EN, **verification report (PDF)**, approve-and-send gate |
| **AI** understand, interpret, extract, missing info, duplicates, **propose solutions**, full process with mandatory validation | ✅ | "ACORA suggests" recommendation with reasons (advisory), pipeline ends at human decision |
| **Security** fictitious data, protect financial data | ✅ | no real data; masked identifiers before the AI |
| **Security** anonymise confidential data | ✅ | IBAN/RIB/card/e-mail/phone masked before every AI call (`utils/anonymize.py`), counts audited |
| **Security** access and permissions | ✅ | login, roles, firm isolation enforced in the backend |
| **Security** **encryption** | ◐ | uploads and sensitive text columns encrypted at rest (Fernet); reference/subject/status/client names stay readable so lists and search work; SQLite file itself not fully encrypted |
| **Security** API keys and passwords | ✅ | env only, scrypt hashes, no secrets in the repository |
| **Security** professional secrecy | ◐ | policy statement in the README/confidentiality notes; a legal review is outside the code |
| **Audit** date/time, data used, action, result, **modifications** | ✅ | audit log + "documents used" + **corrections table** (before/after/who/why), re-verified |
| **Human in the loop** + explain proposals | ✅ | approval gate, extracted data with sources, recommendation reasons |
| **Workflows (Zapier)** | ◐ | outgoing signed webhook + drop folder (`docs/WORKFLOWS.md`); not tested against a real Zapier account |
| **Extra** conversational assistant | ✅ | **Assistant** page (read-only, answers from your files, cites references) |
| **Extra** financial reports, expense/revenue analysis | ✅ | **Reports** page: purchases/sales/VAT balance/result by month, supplier, customer, category; Excel download |
| **Extra** business plan assistance | ✅ | calculated projection + AI narrative with a number guard (any invented number → template) |
| **Extra** simultaneous requests | ✅ | parallel batch processing |
| **Extra** multilingual FR / AR / EN | ◐ | documents, replies, assistant: yes. Interface: navigation, headings, statuses, tabs, main buttons translated; long explanatory sentences stay in English; translations need native review |
| Priorities MUST / SHOULD / COULD | ✅ | all three tiers covered (see `docs/REQUIREMENTS_TRACEABILITY.md`) |

## Honest limits and what is still to do
* **Tests still to write** for: client files, recommendation, PDF report, webhook, drop folder, reporting, assistant, business plan, translations (the privacy/encryption, bank statement, accounting entries and corrections modules have tests). The new screens were exercised by a render check in all 3 languages and by a live run, **not yet photographed** in the browser.
* Search no longer looks inside the client's message text (it is encrypted); reference, subject and client name are searchable.
* Bank-statement matching is a suggestion (amount, date, direction), not a reconciliation.
* The accountant must confirm the expense account of a draft entry: the AI category only suggests it.
* Nothing was tested against real Zapier, a real mailbox or real bank statements (all synthetic).
