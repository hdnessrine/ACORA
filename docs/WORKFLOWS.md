# Workflow automation (Zapier, Make, n8n, Power Automate)
ACORA connects to workflow tools in two safe directions. It never exposes an open inbound API.

## 1. Into ACORA: the drop folder (emails and forms → requests)
ACORA imports every `.eml` file found in `ACORA_DROP_FOLDER` (default `storage/inbox_drop`) when the accountant clicks
**Inbox → Import emails → Import from the drop folder**. Files are moved to `processed/` or `failed/`; the same e-mail is never imported twice
(Message-ID); unknown senders go to "Unassigned sender" for the accountant to assign; unsafe attachments are skipped and reported.

Recipe (Zapier): **Gmail "New email" → Dropbox/Google Drive "Create file from text/attachment"** into a folder that is synced to the
firm's PC, and point `ACORA_DROP_FOLDER` at it. For web forms: **Typeform/Google Forms → "Send email"** to the firm mailbox, or build an `.eml`.
(Direct IMAP is also supported: set `ACORA_IMAP_*`.)

## 2. Out of ACORA: signed webhooks (events → Slack, Sheets, your accounting tool)
Set `ACORA_WEBHOOK_URL` (https) and `ACORA_WEBHOOK_SECRET`. ACORA POSTs JSON `{event, request, status, client, at}` for:
`request.received`, `request.imported`, `request.ready_for_review`, `request.approved`, `request.rejected`, `request.sent_back`, `reply.released`.
No document text or amounts are ever sent. Header `X-ACORA-Signature` = hex HMAC-SHA256 of the raw body with your secret (verify it in the receiving step).

Recipe (Zapier): **Webhooks by Zapier "Catch Hook"** → Slack message "REQ-… is ready for review" / Google Sheets row / email to the manager.

## What is verified
The drop-folder import and the signed webhook were exercised against local files and a local HTTP server. They were **not** tested against a real
Zapier account (that needs the firm's own account).
