# ACORA architecture

**Choice: one local Streamlit app + Python backend modules + SQLite.** Simplest design that satisfies the mission: a single
accountant-facing UI, no separate mobile app (the app is a desktop-browser tool; clients only email documents), no
client portal. Claude is used as the reasoning engine; everything that must be *right* (arithmetic, duplicates, permissions,
approvals) is deterministic code, not AI.

## System
```mermaid
flowchart LR
  C[Client email / upload<br/>simulated inbox] --> UI
  subgraph App["ACORA (one machine)"]
    UI[Streamlit UI<br/>dashboard · inbox · request · audit] --> SVC[Services<br/>request · processing · approval · reply]
    SVC --> DB[(SQLite<br/>requests, documents, extractions,<br/>verifications, approvals, audit, outbox)]
    SVC --> RD[Document reader<br/>PDF text · Tesseract OCR fra+ara]
    SVC --> VER[Verification engine + duplicate detector<br/>pure, deterministic]
    SVC --> AI[AI engine<br/>Claude via Agent SDK, NO tools]
    SVC --> MAIL[Email connector<br/>simulated or SMTP]
  end
  AI -. request & document text only .-> CL[(Claude / Anthropic)]
  RD -. scans only if Tesseract absent .-> CL
  MAIL -. only after accountant approval .-> OUT[Client mailbox]
```

## Pipeline and the human gate
```mermaid
sequenceDiagram
  participant A as Accountant
  participant S as ACORA
  participant L as Claude
  A->>S: Process request
  S->>L: classify request (untrusted text, no tools)
  S->>S: read documents (PDF text / local OCR)
  S->>L: extract fields with page + quote
  S->>S: ground check, arithmetic, VAT, dates, duplicates
  S->>L: draft reply from verified facts (guarded, template fallback)
  S-->>A: Pending review + explained file (NEVER approved)
  A->>S: Approve / send back / reject (+ reason, override)
  A->>S: Approve exact reply text
  S->>S: record decision, audit, release via connector
```

## Data model (SQLite, schema v8)
```mermaid
erDiagram
  FIRM ||--o{ CLIENT : has
  FIRM ||--o{ USER : employs
  CLIENT ||--o{ REQUEST : sends
  REQUEST ||--o{ DOCUMENT : has
  DOCUMENT ||--o{ DOCUMENT_READ : read_as
  DOCUMENT_READ ||--o{ DOCUMENT_PAGE : pages
  DOCUMENT ||--o{ EXTRACTION_RECORD : extracted_as
  REQUEST ||--o{ REQUEST_ANALYSIS : understood_as
  REQUEST ||--o{ VERIFICATION_RESULT : verified_as
  REQUEST ||--o{ REPLY_DRAFT : drafts
  REPLY_DRAFT ||--o| OUTBOX_MESSAGE : released_as
  REQUEST ||--o{ APPROVAL_RECORD : decided_by
  REQUEST ||--o{ REQUEST_COMMENT : comments
  REQUEST ||--o{ AUDIT_EVENT : logged
```
Integrity: foreign keys on, unique/check constraints (decision values, one send per draft), additive migrations with a
stored schema version, conditional UPDATE for race-safe status changes, history rows never overwritten.

## Roles and permissions
| Action | Accountant (own firm) | Accountant (other firm) | Client role* |
|---|---|---|---|
| View requests / documents | yes | **no** | own client only |
| Process, extract, verify, draft | yes | no | no |
| Approve / reject / send back / reopen | yes | no | no |
| Release reply, export CSV, view audit log | yes | no | no |
\*The product is accountant-only; a client-role user exists only to test that the backend refuses it.

## Integrations
Claude (Agent SDK, local login, no API key) · Tesseract OCR (local) · SMTP (optional, off by default). Every external call
has a timeout, validates the response, and reports failure instead of faking success.
