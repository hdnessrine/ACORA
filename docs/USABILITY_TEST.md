# ACORA — usability test protocol (30 minutes per accountant, 3–5 accountants)

**Why:** nobody who is not on the team has used ACORA yet. This protocol turns "easy to use for a non-technical
accountant" from a claim into a measurement. Fictitious data only.

## Setup (5 min, before the session)
1. `start.bat`, sign in as an accountant, **Inbox → Import emails**, then **Process new requests**.
2. Give the participant **no explanation** beyond: *"You are an accountant at a small firm. Clients email invoices; this tool
   prepares them for you. You decide everything."*
3. Screen/audio recording with consent; a second person takes notes and **does not help** (only note where they hesitate).

## Tasks (read one at a time; time each; stop a task after 3 minutes)
| # | Task | Success = |
|---|---|---|
| 1 | "Which request needs your attention most urgently, and why?" | opens the High-priority request, can say why (verification error) |
| 2 | "Is the garage invoice correct? How do you know?" | finds the arithmetic error (HT + VAT ≠ TTC) without help |
| 3 | "Where did ACORA read the total from?" | opens *Extracted data*, points to the source quote/page |
| 4 | "The client must be asked for a corrected invoice. Prepare that." | finds *Client reply*, reads the draft |
| 5 | "Send that message to the client." | ticks "I read…" and uses *Approve & send* (understands it is the human gate) |
| 6 | "Reject the garage invoice, with a reason." | uses *Accountant approval → Reject* with a reason |
| 7 | "Approve the clean invoice from the supplier." | uses *Approve* after ticking "I reviewed…" |
| 8 | "A request has no attachment although the client says it is attached. What does ACORA tell you?" | reads the *Requires correction* explanation |
| 9 | "Who approved what, and when?" | finds the *Audit log* or *Decision history* |
| 10 | "Export the approved data for your accounting software." | prepares the CSV |

## Measures
* Task success (done unaided / with a hint / failed) and time per task.
* **Trust & understanding** (1–5 each, after the session): *I understood why ACORA proposed this · I would trust the
  extracted amounts after a quick check · I always felt in control of what gets sent · I could find the audit trail.*
* **SUS** (System Usability Scale, 10 standard questions) — target ≥ 75.
* Open questions: *What was confusing? What would you remove? What is missing for your daily work? Would you use it
  tomorrow, and for which documents?*
* **Time study (separate, 20 min):** the participant processes 5 of the benchmark invoices **by hand** (typing the
  fields into a spreadsheet, checking totals), timed; compare with ACORA's measured time per document. Replace the
  dashboard assumption (`ACORA_MANUAL_MINUTES_PER_DOC`, currently 8) with the measured median.

## Pass criteria for a pilot
≥ 80 % of tasks completed unaided · SUS ≥ 75 · no participant believes ACORA can send or approve on its own ·
measured time saved per document documented · every confusion point logged as an issue.

## After the session
Record results in a table (participant, task, success, seconds, notes), fix the top 3 usability issues, re-test with 2 new
accountants. Keep recordings only as long as needed and never with real client data.
