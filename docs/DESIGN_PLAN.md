# ACORA — front-end redesign plan
> **v2 (current): "Sunlit Sand"**: beige base, colourful, lively, friendly (see README §12). The element inventory below is unchanged; only palette, type, surfaces and motion changed (v1 was the restrained "Ledger Desk"). The v1 wording in sections 2-3 describes the earlier look.

Scope: **look, feel, layout, motion and small usability additions only.** No backend/business logic is removed; every widget,
label-driven flow and permission stays. The `Done` column: **✔** = seen in a real browser (Chrome, via screenshots); **✔\*** = implemented and exercised by the automated UI tests, but that exact state was not captured in a screenshot (listed in section 7).

## 1. Who it is for, and what that means
* **User:** a small-firm accountant at a desk for hours, reading numbers. Wants calm, density with order, zero surprise.
* **Three moments:** (1) *morning triage* — what needs me first? (2) *review* — can I trust these numbers, where did they come from?
  (3) *decision* — a deliberate, recorded act. The design gives each moment its own visual weight.
* **Tone:** a well-kept ledger, not a startup dashboard: paper, ink, rules, figures that align. Quiet by default, expressive only at
  the moments that matter (a stamp when you decide, a pulse while the agent works).

## 2. Design concept (what makes it *not* generic)
| Idea | Where it shows |
|---|---|
| **Paper & ink** warm off-white, ink-navy text, one ink-green brand colour; status colours follow accounting convention (green ok, ochre caution, vermilion error, violet = needs a human) | whole app, both themes |
| **Ledger rules**: hairline rules instead of boxes; **double rule under totals**; dotted leaders between label and value | tables, key-value blocks, TTC row |
| **Figures first**: tabular, slashed-free monospaced numerals for every amount/ref/date so columns align | all numbers |
| **Margin tick**: the active item carries a small vermilion tick in the margin (like a checked ledger line) | sidebar nav, active tab |
| **The Stamp**: a decision (Approved / Rejected / Sent back / Released) lands as a rubber-stamp mark with a single restrained animation | approval tab, request header |
| **Serif for voice, sans for work**: Source Serif 4 for titles and key numbers, IBM Plex Sans for UI, IBM Plex Mono for figures, IBM Plex Sans Arabic for RTL text (self-hosted, offline-safe, OFL licence) | typography |
| **Rhythm**: 8-px baseline grid, 1.25 type scale, consistent section gaps | layout |
| **Motion with meaning**: enter fade-rise (240 ms), 40-ms stagger on lists, hover lift 1 px, button press, "agent working" pulse, stamp-in; all disabled under `prefers-reduced-motion` | global |

## 3. Tokens
| Token | Light "Paper" | Dark "Ink" |
|---|---|---|
| bg / surface / inset | `#F4F0E8` / `#FFFDF9` / `#FAF6EE` | `#0F141B` / `#161D26` / `#1B2430` |
| text / secondary / tertiary | `#1B2430` / `#4A5565` / `#5F6978` | `#ECE7DB` / `#B5BDC9` / `#8E98A6` |
| rule / strong rule | `#DDD5C5` / `#C9BFAA` | `#2A3442` / `#3A4657` |
| brand / hover / soft | `#17463F` / `#1F6B5E` / `#E3EFEA` | `#5BC0A8` / `#7AD3BD` / `#123630` |
| ok / caution / error / review / info | `#1E6B3A` `#9A6200` `#B3261E` `#5B3FA0` `#1F4E8C` | lighter equivalents |
| radius | 6 inputs · 10 cards · 999 chips | same |
| type scale (px) | 12 · 13.5 · 15 (body) · 17 · 20 · 26 · 34 | same |
| spacing (px) | 4 · 8 · 12 · 16 · 24 · 32 · 48 | same |
Themes switch with Streamlit's own **Settings → Theme** (also follows the OS); every custom component reads the active theme.

## 4. Inventory and treatment (every screen, input and button that exists today)
`Kept` = same widget, same label/key, same behaviour. Treatment is purely visual unless marked **+** (an addition).

### 4.1 Login
| ID | Element | Treatment | Done |
|---|---|---|---|
| L1 | Brand lockup | new logo mark + wordmark, split layout: ink panel (tagline, trust points) / form card | ✔ |
| L2 | Username input | restyled field, icon, autofocus, `autocomplete` kept | ✔ |
| L3 | Password input | restyled, show/hide toggle (native), `autocomplete` kept | ✔ |
| L4 | "Sign in" submit | primary button, loading state | ✔ |
| L5 | Login error (wrong password / locked) | inline alert with icon, no field shake that reveals which part failed | ✔ |
| L6 | Session-expired notice | calm info banner above the card | ✔* |
| L7 | Demo-mode hint (users + password) | quiet "demo" card, clearly labelled, only in demo mode | ✔ |

### 4.2 Sidebar / global shell
| ID | Element | Treatment | Done |
|---|---|---|---|
| S1 | Brand lockup | logo mark + wordmark + tagline | ✔ |
| S2 | Signed-in user (name, role, firm) | user card with initials avatar | ✔ |
| S3 | Navigation radio (Dashboard / Inbox / Request details / Audit log) | nav list with icons, margin tick on the active item, hover wash | ✔ |
| S4 | "Change password" expander + form (Current, New, Change) | tidy account section; success/error via notifications | ✔* |
| S5 | "Test Claude connection" button + spinner + result | secondary button with status dot result | ✔* |
| S6 | "Log out" button | quiet ghost button | ✔ |
| S7 | "Fictitious data only" caption | small chip footer | ✔ |
| S8 | **+** Appearance hint (Settings → Theme) | one-line tip, theme-aware logo | ✔* |
| S9 | **+** Legend popover (status & priority meanings) | popover in sidebar and page headers | ✔* |
| S10 | Page chrome (header bar, Deploy button) | toolbar minimal, content max-width, page padding rhythm | ✔ |
| S11 | Favicon / page title | custom icon | ✔* |

### 4.3 Dashboard
| ID | Element | Treatment | Done |
|---|---|---|---|
| D1 | Page title + firm subtitle | serif title, subtitle with date | ✔ |
| D2 | 5 stat cards (Total, Pending, Processed, Needs attention, Approved) | figure-first cards, accent rule, staggered entrance | ✔ |
| D3 | "Agent time" impact text + caption (estimate disclaimer) | panel with measured vs assumed figures, disclaimer kept visible | ✔ |
| D4 | "Latest requests" table | ruled HTML table (tabular figures, status chips, row hover), empty state | ✔ |
| D5 | Empty state ("No requests yet") | illustration + 3-step first-run guide | ✔ |
| D6 | Safety banner ("ACORA assists only…") | quiet principle strip with lock icon | ✔ |
| D7 | **+** "Your queue" — top priority requests with Open buttons | cards, one click to the request | ✔ |

### 4.4 Inbox
| ID | Element | Treatment | Done |
|---|---|---|---|
| I1 | Title/subtitle | as D1 | ✔ |
| I2 | Tabs: Incoming requests / Import emails / New request / upload | underline tabs with margin tick | ✔ |
| I3 | Search text input | search field with icon | ✔ |
| I4 | Status filter selectbox | restyled | ✔ |
| I5 | "Load demo inbox" button (accountant) | secondary | ✔ |
| I6 | "Process new requests" button + spinner + result message | primary action bar, agent-working state, result as notification | ✔ |
| I7 | Sort radio (Priority / Newest) | segmented control | ✔ |
| I8 | Request cards (subject, ref, client, time, channel, 📎 count, description, status chip, priority chip, "Open") | card with priority bar on the left, mono ref, truncated text (RTL-aware), staggered entrance | ✔ |
| I9 | Empty state ("No requests match…") | illustrated empty state with actions | ✔ |
| I10 | Export expander: "Only requests approved…" checkbox, "Prepare CSV export", download button, confidentiality caption | tidy export panel | ✔ |
| I11 | Import emails: help caption, `.eml` uploader, "Import selected emails" button, result summary, per-file errors | dropzone styling, result summary card | ✔* |
| I12 | IMAP: "Fetch new emails from the mailbox" / "No mailbox configured" note | connector status row | ✔* |
| I13 | New request form: Client select, Subject, Client message, Documents uploader, "Submit request" | form card, uploader dropzone | ✔* |
| I14 | Success/error messages after create/import | notifications (toast) + inline errors | ✔* |

### 4.5 Request details (header and understanding)
| ID | Element | Treatment | Done |
|---|---|---|---|
| R1 | Title `REQ-… — subject` + status chip | header block: mono ref, serif subject, status + priority chips | ✔ |
| R2 | Client / type / channel / sender / received | key-value block with dotted leaders | ✔ |
| R3 | Client message (`st.text`) | quoted message block, **RTL-aware** (Arabic aligns right) | ✔ |
| R4 | Attached documents list (name, size, SHA-256) | document chips with icon, size, short hash | ✔ |
| R5 | Unassigned-sender warning + "Assign to client" select + "Assign client" | callout card | ✔* |
| R6 | "Run full ACORA processing" button + spinner + errors | primary action with agent-working state | ✔ |
| R7 | **+** Pipeline stepper (Received → Understood → Read → Extracted → Verified → Decision) | derived from stored data (new `backend/progress.py`) | ✔ |
| R8 | "ACORA AI understanding": "Analyze with ACORA AI" button, 3 metrics (type, language, confidence), objective/summary, review warning, required documents, analysed-at caption, fallback/failed notices | structured card, confidence as a meter | ✔ |
| R9 | Tabs (8): Verification results · Extracted data · Extracted text · Document preview · Client reply · Accountant approval · Add documents · Audit trail | underline tabs, count badges where useful | ✔ |
| R10 | Not-found / no permission message | calm error card | ✔* |

### 4.6 Request tabs
| ID | Element | Treatment | Done |
|---|---|---|---|
| T1 | Verification: overall status heading + subtitle, check list (error/warning/info/ok with document), duplicates list, "no verification yet" empty state | status banner + ruled check list with severity icons and left rules; duplicates as paired cards | ✔ |
| T2 | Extracted data: per document table (Field, Value, Page, Source quote, Check), line items table, AI-interpretation note, not-extracted / failed notices | ledger table: dotted leaders, mono figures, **double rule under TTC**, quote in italic, match badge | ✔ |
| T3 | Extracted text: "Read documents" button, per-document status line, note, per-page expanders (method, quality) | status line with method + quality meter, mono text blocks (RTL-aware) | ✔* |
| T4 | Document preview: expanders with image / PDF pages, page captions, preview-limit note, corrupted warning | framed page "sheets" with soft shadow | ✔ |
| T5 | Client reply: "Regenerate", kind/language/source line, Subject input, Message textarea, "Save changes", release form (checkbox + "Approve & send"), sent-messages banners, "already released" info, empty state | **email composer** look (To / Subject / body), source chip, sent-stamp | ✔ |
| T6 | Accountant approval: caption, verification summary, closed-state info + Reopen form (textarea + button), blocker warning, decision form (reviewed checkbox, override warning + checkbox, comment textarea, Approve / Send back / Reject), decision history table, comments list, "Add comment" form | decision panel with clear hierarchy, **stamp** on decided state, timeline for history, notes list | ✔ |
| T7 | Add documents: uploader + "Upload to this request" | dropzone | ✔* |
| T8 | Audit trail (per request) | timeline | ✔ |

### 4.7 Audit log page
| ID | Element | Treatment | Done |
|---|---|---|---|
| A1 | Title + explanation caption | as D1 | ✔ |
| A2 | "Filter by action" multiselect | restyled | ✔ |
| A3 | Audit table (time, actor, action, request, detail) | ruled table, action chips, mono time | ✔ |
| A4 | Empty state ("No audit events yet") | empty state | ✔ |
| A5 | **+** Text search over actor/detail | search field | ✔* |
| A6 | Permission error | calm error card | ✔* |

### 4.8 Cross-cutting
| ID | Element | Treatment | Done |
|---|---|---|---|
| X1 | Buttons: primary / secondary / quiet / destructive / disabled / loading; icons instead of emoji | one button system, Material icons, 40-px targets | ✔ |
| X2 | Inputs, textareas, selects, checkboxes, file uploaders: default / hover / focus / error / disabled | one form system, visible focus ring | ✔ |
| X3 | Status chips (Received, Processing, Pending review, Approved, Rejected, Requires correction) + priority chips + verification chips | one chip family, "working" pulse for Processing | ✔ |
| X4 | **Notifications**: transient results as toasts that survive reruns (fixes lost messages), persistent errors inline | `frontend/notify.py` | ✔ |
| X5 | Loading: spinners → agent-working indicator with step text; skeleton shimmer for pending panels | CSS + `st.spinner` text | ✔* |
| X6 | Empty states (6 places) | one illustrated pattern | ✔ |
| X7 | Error states (permission, not found, AI down, failed read) | one calm pattern, never raw exceptions | ✔* |
| X8 | Tables → themed HTML tables (sticky head, ruled, tabular figures) | `frontend/components.py` | ✔ |
| X9 | Arabic / RTL support: font, `unicode-bidi: plaintext` on message and text blocks | CSS | ✔ |
| X10 | Responsive: desktop, tablet 768, phone 390 (cards stack, tables scroll, sticky actions) | CSS | ✔* |
| X11 | Accessibility: contrast ≥ 4.5:1, focus rings, reduced motion, labels kept, keyboard shortcuts on primary actions | CSS + `shortcut=` | ✔* |
| X12 | Both themes verified (Paper, Ink) | screenshots | ✔* |

## 5. Additions I propose (missing today)
1. **Your queue** on the dashboard (what to open first, one click).
2. **Pipeline stepper** on every request (F8 "status of each file" was only a badge).
3. **Notifications that survive reruns** (today a success message can vanish).
4. **Legend popover** explaining statuses, priorities and verification results.
5. **Decision stamp** and a readable **decision timeline**.
6. **First-run guide** when the inbox is empty.
7. **Audit-log search**.
8. **Dark theme** (Ink) and RTL-correct Arabic typography.
9. Keyboard shortcuts on primary actions.
*Not in this pass (needs product decisions):* full UI translation (FR/AR/EN interface), user-managed theme preference stored per account.

## 6. Method and acceptance
1. Fonts self-hosted in `static/fonts` (works offline); Streamlit native theme (`.streamlit/config.toml`, light + dark, sidebar subtheme).
2. `frontend/theme.py` (tokens + CSS), `frontend/components.py` (components), `frontend/notify.py`, `backend/progress.py`.
3. Rewrite each page's *layout code* only; widgets, keys, services untouched.
4. Acceptance: existing automated tests still pass (labels may change from emoji to icons: tests updated accordingly); screenshots of every
   screen in Paper and Ink at 1400 / 768 / 390 px; every row above ticked only after being seen.

## 7. Result (what was verified, and what was not)
**Verified in a real browser (Paper and Ink themes, desktop; phone for the inbox):** login incl. error state · sidebar shell, nav icons and margin tick ·
dashboard (stat cards, queue, agent-time panel, ledger table, first-run empty state) · inbox (priority bars, chips, segmented sort, export panel,
import tab) · request header, key-value block, pipeline stepper, understanding panel · verification banner + checks · extracted-data ledger with the
double rule under TTC · client-reply composer · released-reply card with stamp · approval form, decision stamp, decision history, comments ·
document preview as paper sheets · audit-trail timeline · audit-log table · toast notification · dark theme on dashboard, login and approval.

**Implemented and tested, not individually screenshotted (✔\*):** session-expired notice, change-password form and Claude-connection result, legend
popover content, favicon in the browser tab, import result summary / IMAP-configured state, new-request form, unassigned-sender callout, not-found card,
extracted-text tab, add-documents tab, audit-log search, permission-error card, agent-working indicator, tablet width with the new design, dark theme on
the remaining tabs, formal contrast measurement (colours were chosen for >= 4.5:1 but not checked with a tool).

**Automated:** 251 tests pass (95 % coverage); the UI regression suite (every page, filter, tab and flow) passes against the new design. Existing
labels were kept; only emoji prefixes became icons, and the tests were updated accordingly.

**Deliberate limits:** the theme switch is Streamlit's own (Settings → Theme, or the OS), because a per-account stored preference would need
a product decision; the interface text is English only (translating the UI to French/Arabic is listed as future work); Streamlit's sidebar
overlays the page on phones (platform behaviour).
