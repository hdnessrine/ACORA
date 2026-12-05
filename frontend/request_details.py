import json

import streamlit as st

from backend import analysis_service as an
from backend import approval_manager as am
from backend import mail_intake
from backend import processing_service as ps
from backend import reply_service as rs
from backend import request_service as svc
from backend.security import RateLimited
from backend.request_classifier import TYPE_LABELS
from database.database import session_scope
from frontend.components import preview_document, status_badge
from utils.file_validator import InvalidUpload


def render(user) -> None:
    rid = st.session_state.get("selected_request")
    if rid is None:
        st.title("Request details")
        st.info("Select a request from the Inbox.")
        return
    try:
        with session_scope() as s:
            r = svc.get_request(s, user, rid)
            head = (r.request_ref, r.subject, r.status, "", r.client.name,
                    r.client.reference, r.request_type, r.submitted_at, r.description, r.channel, r.sender)
            docs = [(d.id, d.original_name, d.mime_type, d.size_bytes, d.sha256) for d in r.documents]
            audit = [(a.created_at, a.actor, a.action, a.detail) for a in svc.recent_audit(s, user, rid)]
    except (PermissionError, LookupError) as e:
        st.error(str(e))
        return
    ref, subject, status, _, client, cref, rtype, at, desc, channel, sender = head
    st.title(f"{ref} — {subject or 'Request'}")
    st.markdown(status_badge(status), unsafe_allow_html=True)
    c1, c2 = st.columns([3, 2])
    with c1:
        st.markdown(f"**Client:** {client} ({cref})  \n**Request type:** {rtype}  \n**Channel:** {channel} · "
                    f"**Sender:** {sender}  \n**Received:** {at:%Y-%m-%d %H:%M}")
        st.markdown("**Client message**")
        st.text(desc)
    with c2:
        st.markdown("**Attached documents**")
        if not docs:
            st.warning("No documents attached yet.")
        for did, name, mime, size, sha in docs:
            st.markdown(f"📄 **{name}**  \n<span class='muted'>{size / 1024:.1f} KB · SHA-256 {sha[:12]}…</span>",
                        unsafe_allow_html=True)

    if cref == mail_intake.UNASSIGNED_REF:
        with session_scope() as s:
            options = {f"{c.name} ({c.reference})": c.id for c in svc.list_clients(s, user)
                       if c.reference != mail_intake.UNASSIGNED_REF}
        st.warning("This email came from an address that matches no client. Check who sent it, then assign the right client.")
        pick = st.selectbox("Assign to client", list(options), key=f"assign_{rid}")
        if st.button("Assign client", key=f"assign_btn_{rid}"):
            try:
                with session_scope() as s:
                    mail_intake.reassign_client(s, user, rid, options[pick])
                st.rerun()
            except (ValueError, PermissionError) as e:
                st.error(str(e))
    if st.button("▶ Run full ACORA processing", type="primary", key=f"pipe_{rid}",
                 help="Understand → read documents → extract data → verify → hand to the accountant"):
        with st.spinner("ACORA is working: understanding, reading, extracting and verifying (can take a minute)..."):
            try:
                with session_scope() as s:
                    ps.run_pipeline(s, user, rid)
            except (PermissionError, RateLimited) as e:
                st.error(str(e))
                st.stop()
            except Exception as e:  # noqa: BLE001  safe message: no internals shown to the user
                st.error(f"Processing failed unexpectedly ({e.__class__.__name__}). Nothing was approved or sent.")
                st.stop()
        st.rerun()
    _render_analysis(user, rid)
    tabs = st.tabs(["Verification results", "Extracted data", "Extracted text", "Document preview",
                    "Client reply", "Accountant approval", "Add documents", "Audit trail"])
    with tabs[0]:
        _render_verification(user, rid)
    with tabs[1]:
        _render_extracted_data(user, rid)
    with tabs[2]:
        _render_text_tab(user, rid, bool(docs))
    with tabs[3]:
        if not docs:
            st.info("Nothing to preview.")
        for did, name, mime, *_ in docs:
            with st.expander(name, expanded=len(docs) == 1):
                with session_scope() as s:
                    _, content = svc.read_document_bytes(s, user, did)
                preview_document(mime, content)
    with tabs[4]:
        _render_reply(user, rid)
    with tabs[5]:
        _render_approval(user, rid)
    with tabs[6]:
        files = st.file_uploader("Add PDF/JPG/PNG", type=["pdf", "jpg", "jpeg", "png"], accept_multiple_files=True,
                                 key=f"add_{rid}")
        if st.button("Upload to this request", disabled=not files):
            try:
                with session_scope() as s:
                    n = svc.add_documents(s, user, rid, [(f.name, f.getvalue()) for f in files])
                st.success(f"{n} document(s) added.")
                st.rerun()
            except (InvalidUpload, PermissionError, ValueError) as e:
                st.error(str(e))
    with tabs[7]:
        for when, actor, action, detail in audit:
            st.markdown(f"`{when:%Y-%m-%d %H:%M:%S}` · **{action}** · {actor} — {detail}")


def _render_analysis(user, rid: int) -> None:
    st.subheader("ACORA AI understanding")
    if st.button("🤖 Analyze with ACORA AI", key=f"analyze_{rid}"):
        with st.spinner("Claude is analysing the request..."):
            try:
                with session_scope() as s:
                    an.analyze_request(s, user, rid)
            except PermissionError as e:
                st.error(str(e))
        st.rerun()
    with session_scope() as s:
        a = an.latest_analysis(s, rid)
        if a is None:
            st.info("Not analysed yet.")
            return
        data = dict(outcome=a.outcome, language=a.language, rtype=a.request_type, objective=a.objective,
                    summary=a.summary, required=json.loads(a.required_documents),
                    missing=json.loads(a.missing_documents), n=a.attachments_count, conf=a.confidence,
                    review=a.needs_human_review, reason=a.review_reason, err=a.error_message, at=a.created_at)
    if data["outcome"] not in ("ok", "fallback"):
        st.error(f"AI analysis failed — {data['err']}  \nThis request needs a human to classify it.")
        return
    if data["outcome"] == "fallback":
        st.warning(f"AI unavailable ({data['err']}). The type and language below are a keyword guess, not an AI "
                   "analysis: please confirm them. ACORA will retry the AI on the next run.")
    c1, c2, c3 = st.columns(3)
    c1.metric("Request type", TYPE_LABELS.get(data["rtype"], data["rtype"]))
    c2.metric("Language", data["language"].upper())
    c3.metric("AI confidence", f"{data['conf']:.0%}")
    st.markdown(f"**Client objective:** {data['objective']}  \n**Summary:** {data['summary']}")
    if data["review"]:
        st.warning(f"⚠️ Needs human review: {data['reason'] or 'flagged by the AI'}")
    st.markdown("**Required documents**")
    for doc in data["required"] or ["None identified"]:
        miss = doc in data["missing"]
        st.markdown(f"- {'❌ missing' if miss else ('📎 attached (see the verification results below)' if data['n'] else '—')} · {doc}")
    st.caption(f"Analysed {data['at']:%Y-%m-%d %H:%M} · based on the message and file names; "
               "document contents are read, extracted and checked in the tabs below. AI output is advisory.")


READ_BADGES = {"ok": "✅ Read", "needs_review": "⚠️ Needs human review", "failed": "❌ Could not be read"}
METHOD_LABELS = {"pdf_text": "embedded PDF text", "tesseract": "Tesseract OCR", "claude_vision": "Claude vision (AI)",
                 "mixed": "mixed methods", "": "n/a"}


def _render_text_tab(user, rid: int, has_docs: bool) -> None:
    if st.button("📖 Read documents (OCR for scans & Arabic)", disabled=not has_docs, key=f"read_{rid}"):
        with st.spinner("Reading documents (scans and Arabic pages are sent to Claude vision if Tesseract is absent)..."):
            try:
                with session_scope() as s:
                    an.read_request_documents(s, user, rid)
            except PermissionError as e:
                st.error(str(e))
        st.rerun()
    with session_scope() as s:
        req = svc.get_request(s, user, rid)
        items = []
        for d in req.documents:
            rd = an.latest_read(s, d.id)
            items.append((d.original_name, None if rd is None else dict(
                status=rd.status, method=rd.method, quality=rd.quality, note=rd.note,
                pages=[(p.page_number, p.text, p.method, p.quality) for p in rd.pages])))
    if not items:
        st.info("No documents to read.")
    for name, rd in items:
        st.markdown(f"**{name}**")
        if rd is None:
            st.caption("Not read yet.")
            continue
        st.markdown(f"{READ_BADGES[rd['status']]} · via {METHOD_LABELS.get(rd['method'], rd['method'])} · "
                    f"quality {rd['quality']:.0%}")
        if rd["note"]:
            (st.error if rd["status"] == "failed" else st.warning)(rd["note"])
        for num, text, method, q in rd["pages"]:
            with st.expander(f"Page {num} — {METHOD_LABELS.get(method, method)} — quality {q:.0%}", expanded=False):
                st.text(text or "(no text could be extracted — nothing was invented)")


SEVERITY_ICON = {"error": "🔴", "warning": "🟠", "info": "🔵", "ok": "🟢"}
STATUS_TEXT = {"verified": ("🟢 Verified", "Automated checks passed. Still requires your approval."),
               "warning": ("🟠 Warning", "Something needs your review."),
               "error": ("🔴 Error", "A validation rule failed."),
               "needs_human_review": ("🟣 Needs human review", "Information is uncertain or extraction is unreliable.")}
FIELD_LABELS = {"supplier_name": "Supplier", "supplier_id": "Supplier ID", "invoice_number": "Invoice no.",
                "invoice_date": "Invoice date", "due_date": "Due date", "description": "Description",
                "currency": "Currency", "vat_rate": "VAT rate (%)", "ht": "Total HT", "vat_amount": "VAT amount",
                "ttc": "Total TTC"}


def _render_verification(user, rid: int) -> None:
    with session_scope() as s:
        v = ps.latest_verification(s, rid)
        data = None if v is None else dict(status=v.status, checks=json.loads(v.checks_json),
                                           dups=json.loads(v.duplicates_json), at=v.created_at)
    if data is None:
        st.info("No verification yet. Click “Run full ACORA processing”. Nothing is shown rather than invented.")
        return
    title, sub = STATUS_TEXT[data["status"]]
    st.markdown(f"### {title}")
    st.caption(f"{sub} · verified {data['at']:%Y-%m-%d %H:%M} · ACORA never labels a document as fraudulent: "
               "it reports checks and you decide.")
    order = {"error": 0, "warning": 1, "info": 2, "ok": 3}
    for c in sorted(data["checks"], key=lambda c: order[c["severity"]]):
        doc = f" _({c['document']})_" if c.get("document") else ""
        st.markdown(f"{SEVERITY_ICON[c['severity']]} {c['message']}{doc}")
    if data["dups"]:
        st.markdown("**Possible duplicates**")
        for name, ms in data["dups"].items():
            for m in ms:
                st.markdown(f"- `{name}` ↔ `{m['other_file_name']}` ({m['other_request_ref']}) — "
                            f"**{m['level'].replace('_', ' ')}** · signals: {', '.join(m['signals'])}")


def _render_extracted_data(user, rid: int) -> None:
    from backend.financial_extractor import InvoiceData
    with session_scope() as s:
        req = svc.get_request(s, user, rid)
        items = []
        for d in req.documents:
            rec = ps.latest_extraction(s, d.id)
            items.append((d.original_name, None if rec is None else (rec.outcome, rec.error_message, rec.data_json)))
    if not items:
        st.info("No documents.")
    for name, rec in items:
        st.markdown(f"**{name}**")
        if rec is None:
            st.caption("Not extracted yet.")
            continue
        outcome, err, raw = rec
        if outcome != "ok":
            st.warning(f"Extraction {outcome}: {err}")
            continue
        data = InvoiceData.from_json(raw)
        rows = []
        for key, label in FIELD_LABELS.items():
            f = data.fields.get(key)
            if f is None or not f.value:
                rows.append({"Field": label, "Value": "— missing —", "Page": "", "Source quote": "", "Check": ""})
            else:
                check = "✅ matches document" if f.grounded and f.valid else ("⚠️ not found in text" if not f.grounded else "⚠️ invalid format")
                rows.append({"Field": label, "Value": f.value, "Page": str(f.page) if f.page else "", "Source quote": f.quote or "", "Check": check})
        st.dataframe(rows, hide_index=True, width="stretch")
        if data.lines:
            st.markdown("Line items")
            st.dataframe([{"Description": l.description, "Qty": l.quantity, "Unit price": l.unit_price,
                           "Total": l.total, "Page": str(l.page or ""), "Matches document": "✅" if l.grounded else "⚠️"}
                          for l in data.lines], hide_index=True, width="stretch")
        if data.interpretation_notes:
            st.info(f"AI interpretation (not a document fact): {data.interpretation_notes}")


SOURCE_LABELS = {"ai": "✍️ Written by ACORA AI from verified facts", "template": "📄 Standard template (AI draft unavailable or rejected by safety checks)",
                 "edited": "✏️ Edited by the accountant"}
KIND_LABELS = {"missing_documents": "Request for missing documents", "correction_needed": "Request for a corrected document",
               "acknowledgement": "Acknowledgement of receipt"}


def _render_reply(user, rid: int) -> None:
    st.caption("A draft only. Nothing is sent to the client without the accountant's approval.")
    c1, c2 = st.columns([1, 3])
    if c1.button("🔄 Regenerate", key=f"regen_{rid}", help="Write a new draft from the current facts"):
        with st.spinner("Drafting..."):
            try:
                with session_scope() as s:
                    rs.generate_draft(s, user, rid, force=True)
            except PermissionError as e:
                st.error(str(e))
        st.rerun()
    with session_scope() as s:
        d = rs.latest_draft(s, rid)
        cur = None if d is None else (d.kind, d.language, d.subject, d.body, d.source, d.id)
    if cur is None:
        with session_scope() as s:
            already_sent = bool(am.list_outbox(s, user, rid))
        st.info("The reply was released (see below). Click Regenerate to write a new one." if already_sent
                else "No draft yet. Run full ACORA processing or click Regenerate.")
        _render_outbox(user, rid)
        return
    kind, lang, subject, body, source, did = cur
    c2.markdown(f"**{KIND_LABELS[kind]}** · language: {lang.upper()} · {SOURCE_LABELS[source]}")
    with st.form(f"reply_form_{rid}_{did}"):
        new_subject = st.text_input("Subject", subject)
        new_body = st.text_area("Message", body, height=260)
        if st.form_submit_button("Save changes"):
            try:
                with session_scope() as s:
                    rs.edit_draft(s, user, rid, new_subject, new_body)
                st.rerun()
            except (ValueError, PermissionError) as e:
                st.error(str(e))
    _render_send(user, rid, did, subject, body)


DECISION_LABELS = {"approve": "Approved", "reject": "Rejected", "request_correction": "Sent back for correction",
                   "send": "Reply released", "reopen": "Reopened"}


def _render_send(user, rid: int, did: int, subject: str, body: str) -> None:
    key = f"seen_fp_{rid}"
    shown_fp = st.session_state.get(key) or am.draft_fingerprint(subject, body)   # what the accountant saw last run
    st.session_state[key] = am.draft_fingerprint(subject, body)
    st.markdown("**Release to client**")
    from backend.email_connector import SimulatedConnector, get_connector
    if isinstance(get_connector(), SimulatedConnector):
        st.caption("Only the saved text above is sent (save your edits first). No email server is configured, so the "
                   "approved message is recorded in the outbox and clearly labelled simulated.")
    else:
        st.caption("Only the saved text above is sent (save your edits first). It will be delivered by email through "
                   "the configured SMTP server once you approve.")
    with st.form(f"send_form_{rid}_{did}"):
        ok = st.checkbox("I read this message and approve sending it to the client")
        if st.form_submit_button("Approve & send", type="primary"):
            try:
                with session_scope() as s:
                    am.approve_and_send_reply(s, user, rid, did, shown_fp, reviewed=ok)
                st.rerun()
            except (am.ApprovalError, PermissionError) as e:
                st.error(str(e))
    _render_outbox(user, rid)


def _render_outbox(user, rid: int) -> None:
    with session_scope() as s:
        sent = [(m.sent_at, m.to_address, m.subject, m.status) for m in am.list_outbox(s, user, rid)]
    for at, to, subj, status in sent:
        label = "SENT (SIMULATED: no real email was sent)" if status == "sent_simulated" else "SENT"
        st.success(f"{label} · {at:%Y-%m-%d %H:%M} · to {to} · “{subj}”")


def _render_approval(user, rid: int) -> None:
    try:
        with session_scope() as s:
            state = am.decision_state(s, user, rid)
            hist = [(h.decided_at, h.decided_by_name, h.kind, h.decision, h.comment, h.verification_status, h.override)
                    for h in am.history(s, user, rid)]
            comments = [(c.created_at, c.author_name, c.text) for c in am.list_comments(s, user, rid)]
            status = svc.get_request(s, user, rid).status
    except PermissionError as e:
        st.error(str(e))
        return
    st.caption("ACORA only prepares the file. You decide. Every decision is recorded and cannot be edited.")
    if state.verification_status:
        title = STATUS_TEXT[state.verification_status][0]
        st.markdown(f"**Verification:** {title} · {state.errors} error(s) · {state.warnings} warning(s)")
    if state.closed:
        st.info(f"Current decision: **{status.upper()}**. {state.blockers[0]}")
        with st.form(f"reopen_{rid}"):
            why = st.text_area("Why are you reopening this decision?", height=80)
            if st.form_submit_button("Reopen for review"):
                try:
                    with session_scope() as s:
                        am.reopen(s, user, rid, why)
                    st.rerun()
                except (am.ApprovalError, PermissionError) as e:
                    st.error(str(e))
    elif not state.can_decide:
        st.warning(state.blockers[0])
    else:
        with st.form(f"decision_{rid}"):
            reviewed = st.checkbox("I reviewed the documents and the extracted data")
            override = False
            if state.needs_override:
                st.warning(f"Verification is **{STATUS_TEXT[state.verification_status][0]}**. You can still approve, but you must tick "
                           "the box below and explain why. This is recorded as an override.")
                override = st.checkbox("I understand the issues and approve anyway (override)")
            comment = st.text_area("Comment / reason (required to reject, send back, or override)", height=90)
            c1, c2, c3 = st.columns(3)
            choice = None
            if c1.form_submit_button("✅ Approve", type="primary"):
                choice = "approve"
            if c2.form_submit_button("↩ Send back for correction"):
                choice = "request_correction"
            if c3.form_submit_button("⛔ Reject"):
                choice = "reject"
            if choice:
                try:
                    with session_scope() as s:
                        am.decide(s, user, rid, choice, comment, reviewed=reviewed, override=override)
                    st.rerun()
                except (am.ApprovalError, PermissionError) as e:
                    st.error(str(e))
    st.markdown("**Decision history**")
    if hist:
        st.dataframe([{"When": f"{at:%Y-%m-%d %H:%M}", "Who": who, "Decision": DECISION_LABELS.get(dec, dec),
                       "Verification then": ver, "Override": "yes" if ov else "", "Comment": cm}
                      for at, who, kind, dec, cm, ver, ov in hist], hide_index=True, width="stretch")
    else:
        st.caption("No decision yet.")
    st.markdown("**Internal comments**")
    for at, who, text in comments:
        st.markdown(f"**{who}** · {at:%Y-%m-%d %H:%M}")
        st.text(text)
    with st.form(f"comment_{rid}", clear_on_submit=True):
        text = st.text_area("Add a comment (visible to your firm only)", height=70)
        if st.form_submit_button("Add comment"):
            try:
                with session_scope() as s:
                    am.add_comment(s, user, rid, text)
                st.rerun()
            except (am.ApprovalError, PermissionError) as e:
                st.error(str(e))
