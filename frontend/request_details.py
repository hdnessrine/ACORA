import json

import streamlit as st

from frontend.i18n import t

from backend import analysis_service as an
from backend import approval_manager as am
from backend.accounting_entries import ACCOUNT_LABELS, propose_entry
from backend.bank_statement import StatementData, is_statement_json
from backend import mail_intake
from backend import processing_service as ps
from backend import reply_service as rs
from backend import request_service as svc
from backend.progress import request_progress
from backend.recommendation import recommend
from backend.report_pdf import verification_report
from backend.request_classifier import TYPE_LABELS
from backend.security import RateLimited
from database.database import session_scope
from frontend import notify
from frontend.components import (SafeHtml, callout, chip, docchip, empty_state, esc, icons, kv, ledger_table, md, meter, page_header,
                                 preview_document, priority_badge, quote, section, stamp, status_badge, stepper, timeline,
                                 verification_badge)
from utils.file_validator import InvalidUpload

SEVERITY = {"error": ("err", "alert"), "warning": ("warn", "alert"), "info": ("info", "info"), "ok": ("ok", "check")}
STATUS_TEXT = {"verified": ("Verified", "ok", "Automated checks passed. Still requires your approval."),
               "warning": ("Warning", "warn", "Something needs your review."),
               "error": ("Error", "err", "A validation rule failed."),
               "needs_human_review": ("Needs human review", "rev", "Information is uncertain or extraction is unreliable.")}
FIELD_LABELS = {"supplier_name": "Supplier (issuer)", "supplier_id": "Supplier ID", "customer_name": "Customer (billed to)", "invoice_number": "Invoice no.",
                "invoice_date": "Invoice date", "due_date": "Due date", "description": "Description",
                "currency": "Currency", "vat_rate": "VAT rate (%)", "ht": "Total HT", "vat_amount": "VAT amount",
                "ttc": "Total TTC"}
FIGURE_FIELDS = {"supplier_id", "invoice_number", "invoice_date", "due_date", "currency", "vat_rate", "ht", "vat_amount", "ttc"}
READ_STATUS = {"ok": ("ok", "Read"), "needs_review": ("rev", "Needs human review"), "failed": ("err", "Could not be read")}
METHOD_LABELS = {"pdf_text": "embedded PDF text", "tesseract": "Tesseract OCR", "claude_vision": "Claude vision (AI)",
                 "tesseract+vision": "Tesseract + Claude vision (two readers)", "mixed": "mixed methods", "": "n/a"}
SOURCE_LABELS = {"ai": ("info", "Written by ACORA AI from verified facts"),
                 "template": ("neutral", "Standard template (AI draft unavailable or rejected by safety checks)"),
                 "edited": ("rev", "Edited by the accountant")}
KIND_LABELS = {"missing_documents": "Request for missing documents", "correction_needed": "Request for a corrected document",
               "acknowledgement": "Acknowledgement of receipt"}
DECISION_LABELS = {"approve": ("ok", "Approved"), "reject": ("err", "Rejected"), "request_correction": ("warn", "Sent back for correction"),
                   "send": ("info", "Reply released"), "reopen": ("neutral", "Reopened")}
STAMPS = {"approved": ("Approved", "ok"), "rejected": ("Rejected", "err")}
AUDIT_KIND = {"decision_approve": "ok", "reply_released": "ok", "decision_reject": "err", "approval_override": "warn",
              "decision_request_correction": "warn", "ai_analysis_failed": "warn", "extraction_fallback": "warn"}


def render(user) -> None:
    rid = st.session_state.get("selected_request")
    if rid is None:
        page_header("Request details", "Select a request from the Inbox to review it.", eyebrow="Review")
        empty_state("No request selected", "Open a request from the Inbox, or from “Your queue” on the dashboard.")
        return
    try:
        with session_scope() as s:
            r = svc.get_request(s, user, rid)
            head = (r.request_ref, r.subject, r.status, r.client.name, r.client.reference, r.request_type, r.submitted_at,
                    r.description, r.channel, r.sender)
            docs = [(d.id, d.original_name, d.mime_type, d.size_bytes, d.sha256) for d in r.documents]
            audit = [(a.created_at, a.actor, a.action, a.detail) for a in svc.recent_audit(s, user, rid)]
            prio = ps.priority_of(s, r)
            steps = request_progress(s, r)
            rec = recommend(s, r)
    except (PermissionError, LookupError) as e:
        page_header("Request details", eyebrow="Review")
        callout("err", "This request cannot be shown", str(e))
        return
    ref, subject, status, client, cref, rtype, at, desc, channel, sender = head
    page_header(subject or "Request", eyebrow="Request", ref=ref, chips=status_badge(status) + " " + priority_badge(*prio))

    c1, c2 = st.columns([3, 2], gap="large")
    with c1:
        md(kv([("Client", f"{client} ({cref})"), ("Request type", rtype), ("Channel", channel), ("Sender", sender),
               ("Received", SafeHtml(f'<span class="mono">{at:%Y-%m-%d %H:%M}</span>'))]))
        md('<div class="small" style="margin:.9rem 0 .35rem">Client message</div>' + quote(desc))
    with c2:
        md('<div class="small" style="margin-bottom:.4rem">Attached documents</div>')
        if not docs:
            callout("warn", "No documents attached yet", "Use “Add documents” below, or wait for the client’s reply.")
        md("".join(docchip(name, f"{size / 1024:.1f} KB · {sha[:8]}") for _, name, _, size, sha in docs))

    stepper(steps)
    callout(rec.tone, f"{t('ACORA suggests')}: {rec.title}", " · ".join(rec.reasons))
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
                notify.notify("Client assigned.", "success")
                st.rerun()
            except (ValueError, PermissionError) as e:
                st.error(str(e))
    if st.button(t("Run full ACORA processing"), type="primary", key=f"pipe_{rid}", icon=":material/play_arrow:",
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
        notify.notify("Processing finished: the file is ready for your review.", "success")
        st.rerun()
    if st.button("Prepare verification report (PDF)", key=f"rep_{rid}", icon=":material/picture_as_pdf:"):
        with session_scope() as s:
            st.session_state[f"report_{rid}"] = verification_report(s, user, rid)
    if f"report_{rid}" in st.session_state:
        st.download_button(t("Download verification report (PDF)"), st.session_state[f"report_{rid}"], file_name=f"{ref}_verification_report.pdf",
                           mime="application/pdf", icon=":material/download:", key=f"dl_{rid}")
    _render_analysis(user, rid)
    tabs = st.tabs([t(x) for x in ("Verification results", "Extracted data", "Extracted text", "Document preview",
                                   "Client reply", "Accountant approval", "Add documents", "Audit trail")])
    with tabs[0]:
        _render_verification(user, rid)
    with tabs[1]:
        _render_extracted_data(user, rid)
    with tabs[2]:
        _render_text_tab(user, rid, bool(docs))
    with tabs[3]:
        if not docs:
            empty_state("Nothing to preview", "This request has no documents yet.")
        for did, name, mime, *_ in docs:
            with st.expander(name, expanded=len(docs) == 1, icon=":material/description:"):
                with session_scope() as s:
                    _, content = svc.read_document_bytes(s, user, did)
                preview_document(mime, content)
    with tabs[4]:
        _render_reply(user, rid, sender)
    with tabs[5]:
        _render_approval(user, rid)
    with tabs[6]:
        files = st.file_uploader("Add PDF/JPG/PNG", type=["pdf", "jpg", "jpeg", "png"], accept_multiple_files=True,
                                 key=f"add_{rid}")
        if st.button("Upload to this request", disabled=not files, icon=":material/upload:"):
            try:
                with session_scope() as s:
                    n = svc.add_documents(s, user, rid, [(f.name, f.getvalue()) for f in files])
                notify.notify(f"{n} document(s) added.", "success")
                st.rerun()
            except (InvalidUpload, PermissionError, ValueError) as e:
                st.error(str(e))
    with tabs[7]:
        md(timeline([(AUDIT_KIND.get(action, ""), action.replace("_", " ").capitalize(), f"{when:%Y-%m-%d %H:%M:%S}",
                      f"{actor}: {detail}") for when, actor, action, detail in audit]) if audit else "")


def _render_analysis(user, rid: int) -> None:
    section("ACORA AI understanding", "based on the message and file names")
    if st.button(t("Analyze with ACORA AI"), key=f"analyze_{rid}", icon=":material/psychology:"):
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
            md('<div class="panel inset muted">Not analysed yet. Click “Run full ACORA processing” or “Analyze with ACORA AI”.</div>')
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
    c3.markdown(meter(data["conf"]), unsafe_allow_html=True)
    md('<div style="margin-top:1rem"><div class="small">Client objective</div>'
       f'<div dir="auto" style="margin-bottom:.7rem">{esc(data["objective"])}</div><div class="small">Summary</div>'
       f'<div dir="auto">{esc(data["summary"])}</div></div>')
    if data["review"]:
        st.warning(f"Needs human review: {data['reason'] or 'flagged by the AI'}")
    req_items = ""
    for doc in data["required"] or ["None identified"]:
        miss = doc in data["missing"]
        state = chip("Missing", "err") if miss else (chip("Attached", "ok") if data["n"] else chip("Not required", "neutral"))
        req_items += f'<div style="display:flex;gap:.6rem;align-items:center;padding:.25rem 0">{state}<span dir="auto">{esc(doc)}</span></div>'
    md('<div class="small" style="margin:.8rem 0 .2rem">Required documents</div>' + req_items
       + f'<div class="small" style="margin-top:.5rem">Analysed {data["at"]:%Y-%m-%d %H:%M} · contents are read, extracted and '
         "checked in the tabs below. AI output is advisory.</div>")


def _render_text_tab(user, rid: int, has_docs: bool) -> None:
    if st.button("Read documents (OCR for scans & Arabic)", disabled=not has_docs, key=f"read_{rid}", icon=":material/document_scanner:"):
        with st.spinner("Reading documents (scans and Arabic pages are sent to Claude vision if Tesseract is absent)..."):
            try:
                with session_scope() as s:
                    an.read_request_documents(s, user, rid)
            except PermissionError as e:
                st.error(str(e))
        notify.notify("Documents read.", "success")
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
        empty_state("No documents to read", "Add a document first.")
    for name, rd in items:
        md(f'<div style="margin:1.1rem 0 .3rem;font-weight:600" dir="auto">{icons.svg("file", 16)} {esc(name)}</div>')
        if rd is None:
            md('<div class="small">Not read yet.</div>')
            continue
        kind, label = READ_STATUS[rd["status"]]
        md(f'{chip(label, kind)} <span class="small"> via {esc(METHOD_LABELS.get(rd["method"], rd["method"]))} · quality '
           f'<span class="mono">{rd["quality"]:.0%}</span></span>{meter(rd["quality"], 0.5)}')
        if rd["note"]:
            (st.error if rd["status"] == "failed" else st.warning)(rd["note"])
        for num, text, method, q in rd["pages"]:
            with st.expander(f"Page {num} — {METHOD_LABELS.get(method, method)} — quality {q:.0%}", expanded=False):
                md(quote(text or "(no text could be extracted — nothing was invented)"))


def _render_verification(user, rid: int) -> None:
    with session_scope() as s:
        v = ps.latest_verification(s, rid)
        data = None if v is None else dict(status=v.status, checks=json.loads(v.checks_json),
                                           dups=json.loads(v.duplicates_json), at=v.created_at)
    if data is None:
        empty_state("No verification yet", "Click “Run full ACORA processing”. Nothing is shown rather than invented.")
        return
    title, kind, sub = STATUS_TEXT[data["status"]]
    n_err = sum(c["severity"] == "error" for c in data["checks"])
    n_warn = sum(c["severity"] == "warning" for c in data["checks"])
    md(f'<div class="banner {kind} rise"><div><div class="bt">{esc(title)}</div><div class="bs">{esc(sub)} · '
       f'<span class="mono">{n_err}</span> error(s) · <span class="mono">{n_warn}</span> warning(s) · verified '
       f'<span class="mono">{data["at"]:%Y-%m-%d %H:%M}</span></div><div class="bs">ACORA never labels a document as fraudulent: '
       "it reports checks and you decide.</div></div></div>")
    order = {"error": 0, "warning": 1, "info": 2, "ok": 3}
    items = ""
    for i, c in enumerate(sorted(data["checks"], key=lambda c: order[c["severity"]])):
        k, ic = SEVERITY[c["severity"]]
        doc = f'<div class="doc">{esc(c["document"])}</div>' if c.get("document") else ""
        items += (f'<div class="check {k}" style="--d:{min(i, 10) * 30}ms"><span class="ci">{icons.svg(ic, 18)}</span>'
                  f'<div><div>{esc(c["message"])}</div>{doc}</div></div>')
    md(f'<div class="checks">{items}</div>')
    if data["dups"]:
        section("Possible duplicates")
        rows = [[SafeHtml(f'<span class="mono">{esc(name)}</span>'), SafeHtml(f'<span class="mono">{esc(m["other_file_name"])}</span>'),
                 m["other_request_ref"], SafeHtml(chip(m["level"].replace("_", " "), "err" if m["level"] == "exact_file" else "warn")),
                 ", ".join(m["signals"])] for name, ms in data["dups"].items() for m in ms]
        md(ledger_table(["This file", "Matches", "Request", "Level", "Signals"], rows))


def _render_corrections(user, rid: int) -> None:
    with session_scope() as s:
        rows = [(c.created_at, c.by_name, c.field, c.old_value, c.new_value, c.reason) for c in ps.list_corrections(s, user, rid)]
    if rows:
        section("Corrections made", "who changed what, and why")
        md(ledger_table(["When", "Who", "Field", "Before", "After", "Reason"],
                        [[SafeHtml(f'<span class="mono">{at:%Y-%m-%d %H:%M}</span>'), who.split(" (")[0], FIELD_LABELS.get(f, f), SafeHtml(f'<span class="mono">{esc(o)}</span>'),
                          SafeHtml(f'<span class="mono">{esc(n)}</span>'), SafeHtml(f'<span dir="auto">{esc(r)}</span>')] for at, who, f, o, n, r in rows]))


def _render_extracted_data(user, rid: int) -> None:
    from backend.financial_extractor import InvoiceData
    _render_corrections(user, rid)
    with session_scope() as s:
        req = svc.get_request(s, user, rid)
        items = []
        for d in req.documents:
            rec = ps.latest_extraction(s, d.id)
            items.append((d.id, d.original_name, None if rec is None else (rec.outcome, rec.error_message, rec.data_json)))
    if not items:
        empty_state("No documents", "Nothing to extract from yet.")
    for doc_id, name, rec in items:
        md(f'<div style="margin:1.1rem 0 .5rem;font-weight:600" dir="auto">{icons.svg("file", 16)} {esc(name)}</div>')
        if rec is None:
            md('<div class="small">Not extracted yet.</div>')
            continue
        outcome, err, raw = rec
        if outcome != "ok":
            st.warning(f"Extraction {outcome}: {err}")
            continue
        if is_statement_json(raw):
            _render_statement(StatementData.from_json(raw))
            continue
        data = InvoiceData.from_json(raw)
        kind_chip = {"purchase": chip("Purchase invoice", "info", dot=False), "sale": chip("Sales invoice", "ok", dot=False)}.get(data.direction, chip("Direction unknown", "neutral", dot=False))
        md(f'{kind_chip} {chip(data.document_type.replace("_", " "), "outline", dot=False)}'
           + (f' <span class="small">Category (AI interpretation, not a document fact): <b>{esc(data.category)}</b></span>' if data.category else ""))
        rows, ttc_row = [], None
        for key, label in FIELD_LABELS.items():
            f = data.fields.get(key)
            if key == "ttc":
                ttc_row = len(rows)
            if f is None or not f.value:
                rows.append([label, SafeHtml('<span class="missing">— missing —</span>'), "", "", ""])
                continue
            check = (chip("Matches document", "ok") if f.grounded and f.valid else
                     chip("Not found in text", "warn") if not f.grounded else chip("Invalid format", "warn"))
            val = f'<span class="mono">{esc(f.value)}</span>' if key in FIGURE_FIELDS else f'<span dir="auto">{esc(f.value)}</span>'
            if f.origin == "rule_based":
                val += " " + chip("rule reader", "info", dot=False, title="Filled by the independent rule reader")
            if f.origin == "accountant":
                val += " " + chip("corrected by you", "rev", dot=False, title="Overwritten by an accountant; the change is recorded")
            rows.append([label, SafeHtml(val), SafeHtml(f'<span class="mono">{f.page}</span>' if f.page else ""),
                         SafeHtml(f'<span class="qt">{esc(f.quote or "")}</span>'), SafeHtml(check)])
        md(ledger_table(["Field", "Value", "Page", "Source quote", "Check"], rows, total_rows={ttc_row} if ttc_row is not None else None))
        if data.lines:
            md('<div class="small" style="margin:1rem 0 .4rem">Line items</div>')
            md(ledger_table(["Description", "Qty", "Unit price", "Total", "Page", "Matches document"],
                            [[SafeHtml(f'<span dir="auto">{esc(l.description)}</span>'), l.quantity, l.unit_price, l.total, str(l.page or ""),
                              SafeHtml(chip("Yes", "ok") if l.grounded else chip("No", "warn"))] for l in data.lines], numeric={1, 2, 3}))
        with st.expander("Correct a value", icon=":material/edit:"):
            st.caption("Fix a wrong or missing value. The change (before, after, who, why) is recorded and the file is verified again.")
            with st.form(f"correct_{doc_id}"):
                fkey = st.selectbox("Field", list(FIELD_LABELS), format_func=lambda k: FIELD_LABELS[k], key=f"cf_{doc_id}")
                newv = st.text_input("Corrected value", key=f"cv_{doc_id}")
                why = st.text_input("Reason for the correction", key=f"cr_{doc_id}")
                if st.form_submit_button(t("Save correction"), icon=":material/save:"):
                    try:
                        with session_scope() as s:
                            ps.correct_field(s, user, rid, doc_id, fkey, newv, why)
                        notify.notify("Correction recorded and the file verified again.", "success")
                        st.rerun()
                    except (ValueError, LookupError, PermissionError) as e:
                        st.error(str(e))
        entry = propose_entry(data)
        if entry is not None:
            section("Proposed accounting entry", "draft: nothing is posted")
            md(f'<div class="small" style="margin-bottom:.4rem">Journal <b>{esc(entry.journal)}</b> · <span class="mono">{esc(entry.date or "no date")}</span> · '
               f'piece <span class="mono">{esc(entry.piece or "-")}</span></div>'
               + ledger_table(["Account", "Label", "Debit", "Credit"],
                              [[SafeHtml(f'<span class="mono">{esc(l.account)}</span>'), f"{ACCOUNT_LABELS.get(l.account, '')} · {l.label}",
                                format(l.debit, "f") if l.debit else "", format(l.credit, "f") if l.credit else ""] for l in entry.lines]
                              + [["", "Total", format(entry.total_debit, "f"), format(entry.total_credit, "f")]], numeric={2, 3},
                              total_rows={len(entry.lines)}))
            for note in entry.notes:
                callout("warn" if not entry.balanced else "info", "Check before posting", note)
        if data.interpretation_notes:
            st.info(f"AI interpretation (not a document fact): {data.interpretation_notes}")


STATEMENT_LABELS = {"bank_name": "Bank", "account_holder": "Account holder", "account_number": "Account number", "period_start": "Period start",
                    "period_end": "Period end", "opening_balance": "Opening balance", "closing_balance": "Closing balance", "currency": "Currency"}


def _render_statement(st_: StatementData) -> None:
    md('<div class="small" style="margin-bottom:.4rem">Bank statement (relevé bancaire). Account numbers were masked before the AI read the text.</div>')
    rows, closing_row = [], None
    for key, label in STATEMENT_LABELS.items():
        f = st_.fields.get(key)
        if key == "closing_balance":
            closing_row = len(rows)
        if f is None or not f.value:
            rows.append([label, SafeHtml('<span class="missing">— missing —</span>'), "", "", ""])
            continue
        check = chip("Matches document", "ok") if f.grounded and f.valid else chip("Not found in text", "warn")
        rows.append([label, SafeHtml(f'<span class="mono">{esc(f.value)}</span>'), SafeHtml(f'<span class="mono">{f.page}</span>' if f.page else ""),
                     SafeHtml(f'<span class="qt">{esc(f.quote or "")}</span>'), SafeHtml(check)])
    md(ledger_table(["Field", "Value", "Page", "Source quote", "Check"], rows, total_rows={closing_row} if closing_row is not None else None))
    md('<div class="small" style="margin:1rem 0 .4rem">Transactions (negative = money out)</div>')
    md(ledger_table(["Date", "Label", "Amount", "Page", "Matches document"],
                    [[SafeHtml(f'<span class="mono">{esc(t.date or "")}</span>'), SafeHtml(f'<span dir="auto">{esc(t.label)}</span>'), t.amount, str(t.page or ""),
                      SafeHtml(chip("Yes", "ok") if t.grounded else chip("No", "warn"))] for t in st_.txns], numeric={2}, empty="No transaction found."))


def _render_reply(user, rid: int, sender: str) -> None:
    md('<div class="small" style="margin-bottom:.6rem">A draft only. Nothing is sent to the client without the accountant\'s approval.</div>')
    c1, _ = st.columns([1, 3])
    if c1.button(t("Regenerate"), key=f"regen_{rid}", help="Write a new draft from the current facts", icon=":material/refresh:"):
        with st.spinner("Drafting..."):
            try:
                with session_scope() as s:
                    rs.generate_draft(s, user, rid, force=True)
            except PermissionError as e:
                st.error(str(e))
        notify.notify("New draft written.", "success")
        st.rerun()
    with session_scope() as s:
        d = rs.latest_draft(s, rid)
        cur = None if d is None else (d.kind, d.language, d.subject, d.body, d.source, d.id)
    if cur is None:
        with session_scope() as s:
            already_sent = bool(am.list_outbox(s, user, rid))
        if already_sent:
            callout("ok", "The reply was released", "See the message below. Click Regenerate to write a new one.")
        else:
            empty_state("No draft yet", "Run full ACORA processing, or click Regenerate.")
        _render_outbox(user, rid)
        return
    kind, lang, subject, body, source, did = cur
    skind, slabel = SOURCE_LABELS[source]
    md(f'<div style="margin:.2rem 0 .6rem"><b>{esc(KIND_LABELS[kind])}</b> · language <span class="mono">{esc(lang.upper())}</span> '
       f'{chip(slabel, skind, dot=False)}</div>'
       f'<div class="mailhead"><span class="k">To</span><span class="v">{esc(sender)}</span>'
       f'<span class="k">Status</span><span class="v">{chip("Draft: not sent", "warn")}</span></div>')
    with st.form(f"reply_form_{rid}_{did}"):
        new_subject = st.text_input("Subject", subject)
        new_body = st.text_area("Message", body, height=260)
        if st.form_submit_button(t("Save changes"), icon=":material/save:"):
            try:
                with session_scope() as s:
                    rs.edit_draft(s, user, rid, new_subject, new_body)
                notify.notify("Draft saved.", "success")
                st.rerun()
            except (ValueError, PermissionError) as e:
                st.error(str(e))
    _render_send(user, rid, did, subject, body)


def _render_send(user, rid: int, did: int, subject: str, body: str) -> None:
    key = f"seen_fp_{rid}"
    shown_fp = st.session_state.get(key) or am.draft_fingerprint(subject, body)   # what the accountant saw last run
    st.session_state[key] = am.draft_fingerprint(subject, body)
    section("Release to client")
    from backend.email_connector import SimulatedConnector, get_connector
    if isinstance(get_connector(), SimulatedConnector):
        st.caption("Only the saved text above is sent (save your edits first). No email server is configured, so the "
                   "approved message is recorded in the outbox and clearly labelled simulated.")
    else:
        st.caption("Only the saved text above is sent (save your edits first). It will be delivered by email through "
                   "the configured SMTP server once you approve.")
    with st.form(f"send_form_{rid}_{did}"):
        ok = st.checkbox("I read this message and approve sending it to the client")
        if st.form_submit_button(t("Approve & send"), type="primary", icon=":material/send:"):
            try:
                with session_scope() as s:
                    am.approve_and_send_reply(s, user, rid, did, shown_fp, reviewed=ok)
                notify.notify("Reply released to the client.", "success")
                st.rerun()
            except (am.ApprovalError, PermissionError) as e:
                st.error(str(e))
    _render_outbox(user, rid)


def _render_outbox(user, rid: int) -> None:
    with session_scope() as s:
        sent = [(m.sent_at, m.to_address, m.subject, m.status) for m in am.list_outbox(s, user, rid)]
    for at, to, subj, status in sent:
        label = "SENT (SIMULATED: no real email was sent)" if status == "sent_simulated" else "SENT"
        md(f'<div class="sent rise">{stamp("Sent" if status != "sent_simulated" else "Simulated", "ok" if status != "sent_simulated" else "info")}'
           f'<div><div><b>{esc(label)}</b></div><div class="small"><span class="mono">{at:%Y-%m-%d %H:%M}</span> · to {esc(to)} · '
           f'“<span dir="auto">{esc(subj)}</span>”</div></div></div>')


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
    md('<div class="small" style="margin-bottom:.6rem">ACORA only prepares the file. You decide. Every decision is recorded and cannot be edited.</div>')
    if state.verification_status:
        _title, _kind, _ = STATUS_TEXT[state.verification_status]
        md(f'<div style="margin:.2rem 0 .8rem"><span class="small">Verification</span> {verification_badge(state.verification_status)} '
           f'<span class="small"><span class="mono">{state.errors}</span> error(s) · <span class="mono">{state.warnings}</span> warning(s)</span></div>')
    if state.closed:
        word, kind = STAMPS.get(status, (status, "info"))
        md(f'<div style="margin:.6rem 0 1.2rem">{stamp(word, kind)}</div><div class="small" style="margin-bottom:.6rem">{esc(state.blockers[0])}</div>')
        with st.form(f"reopen_{rid}"):
            why = st.text_area("Why are you reopening this decision?", height=80)
            if st.form_submit_button(t("Reopen for review"), icon=":material/undo:"):
                try:
                    with session_scope() as s:
                        am.reopen(s, user, rid, why)
                    notify.notify("Decision reopened.", "info")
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
            if c1.form_submit_button(t("Approve"), type="primary", icon=":material/check:", width="stretch"):
                choice = "approve"
            if c2.form_submit_button(t("Send back for correction"), icon=":material/undo:", width="stretch"):
                choice = "request_correction"
            if c3.form_submit_button(t("Reject"), icon=":material/block:", width="stretch"):
                choice = "reject"
            if choice:
                try:
                    with session_scope() as s:
                        am.decide(s, user, rid, choice, comment, reviewed=reviewed, override=override)
                    notify.notify(f"Decision recorded: {DECISION_LABELS[choice][1]}.", "success")
                    st.rerun()
                except (am.ApprovalError, PermissionError) as e:
                    st.error(str(e))
    section("Decision history")
    if hist:
        rows = [[SafeHtml(f'<span class="mono">{at:%Y-%m-%d %H:%M}</span>'), who, SafeHtml(chip(DECISION_LABELS.get(dec, ("neutral", dec))[1],
                 DECISION_LABELS.get(dec, ("neutral", dec))[0])), ver.replace("_", " "), "yes" if ov else "",
                 SafeHtml(f'<span dir="auto">{esc(cm)}</span>')] for at, who, kind, dec, cm, ver, ov in hist]
        md(ledger_table(["When", "Who", "Decision", "Verification then", "Override", "Comment"], rows))
    else:
        md('<div class="panel inset muted">No decision yet.</div>')
    section("Internal comments", "visible to your firm only")
    md("".join(f'<div class="note"><div class="nh">{esc(who)} · <span class="mono">{at:%Y-%m-%d %H:%M}</span></div>'
               f'<div dir="auto">{esc(text)}</div></div>' for at, who, text in comments))
    with st.form(f"comment_{rid}", clear_on_submit=True):
        text = st.text_area("Add a comment (visible to your firm only)", height=70)
        if st.form_submit_button(t("Add comment"), icon=":material/add_comment:"):
            try:
                with session_scope() as s:
                    am.add_comment(s, user, rid, text)
                notify.notify("Comment added.", "success")
                st.rerun()
            except (am.ApprovalError, PermissionError) as e:
                st.error(str(e))
