import streamlit as st

from frontend.i18n import t

from backend import exports, mail_intake
from backend import processing_service as ps
from backend import request_service as svc
from backend.demo_data import load_demo_inbox
from database.database import session_scope
from database.models import STATUS_LABELS
from frontend import nav, notify
from frontend.components import (callout, empty_state, esc, icons, legend, md, page_header, priority_badge, section,
                                 status_badge)
from utils.file_validator import InvalidUpload


def render(user) -> None:
    page_header("Inbox", "Incoming client emails, uploads and everything waiting for ACORA or for you.", eyebrow="Requests")
    tab_inbox, tab_mail, tab_new = st.tabs([t("Incoming requests"), t("Import emails"), t("New request / upload")])

    with tab_inbox:
        c1, c2, c3 = st.columns([3, 2, 2])
        search = c1.text_input("Search", placeholder="Search reference, subject or client", label_visibility="collapsed",
                               icon=":material/search:")
        label_to_key = {v: k for k, v in STATUS_LABELS.items()}
        chosen = c2.selectbox("Status", ["All statuses"] + list(STATUS_LABELS.values()), label_visibility="collapsed")
        if user.role == "accountant" and c3.button(t("Load demo inbox"), help="Adds 5 fictitious client emails (never twice)",
                                                   icon=":material/mark_email_unread:", width="stretch"):
            with session_scope() as s:
                n = load_demo_inbox(s, user)
            notify.notify(f"{n} simulated email(s) received." if n else "The demo emails are already in the inbox.", "success" if n else "info")
            st.rerun()
        a1, a2 = st.columns([3, 2])
        if a1.button("Process new requests (full ACORA run)", type="primary", icon=":material/play_arrow:",
                     help="For every new request: understand, read documents, extract data, verify"):
            with st.spinner("ACORA is processing the new requests (about a minute each)..."):
                with session_scope() as s:
                    done, failed, err = ps.process_all_unprocessed(s, user)
            notify.notify(f"Processed {done} request(s), {failed} failed" + (f". {err}" if err else "") + ". Review them below.",
                          "warning" if failed or err else "success")
            st.rerun()
        with a2:
            md('<div style="height:.3rem"></div>')
            sort = st.radio("Sort", ["Priority", "Newest"], horizontal=True, label_visibility="collapsed")
        with session_scope() as s:
            reqs = svc.list_requests(s, user, label_to_key.get(chosen), search)
            ranked = ps.prioritized(s, reqs) if sort == "Priority" else [(r, *ps.priority_of(s, r)) for r in reqs]
            data = [(r.id, r.request_ref, r.client.name, r.subject, r.description, r.status,
                     r.submitted_at, len(r.documents), r.channel, prio, why) for r, prio, why in ranked]
        if not data:
            if search or chosen != "All statuses":
                empty_state("Nothing matches", "No request fits this search or status. Clear the filters to see everything.")
            else:
                empty_state("The inbox is empty", "No client email has arrived yet.",
                            ["Click “Load demo inbox” to receive five fictitious emails,",
                             "or open “Import emails” to import .eml files,", "or create a request under “New request / upload”."])
        for i, (rid, ref, client, subject, desc, status, at, ndocs, channel, prio, why) in enumerate(data):
            with st.container(border=True):
                md(f'<div class="pri-marker pri-{prio}"></div>')
                left, right = st.columns([6, 1.3])
                snippet = desc[:230] + ("…" if len(desc) > 230 else "")
                left.markdown(
                    f'<div class="rc" style="--d:{min(i, 8) * 35}ms"><div class="meta">'
                    f'<span class="ref mono">{esc(ref)}</span><span>{esc(client)}</span><span class="mono">{at:%Y-%m-%d %H:%M}</span>'
                    f'<span>{esc(channel)}</span><span>{icons.svg("clip", 14)} {ndocs}</span></div>'
                    f'<div class="subj" dir="auto">{esc(subject or "(no subject)")}</div>'
                    f'<div class="snippet" dir="auto">{esc(snippet)}</div></div>', unsafe_allow_html=True)
                right.markdown(f'<div style="text-align:right">{status_badge(status)}<div style="height:.35rem"></div>'
                               f'{priority_badge(prio, why)}<div class="why small" style="margin-top:.3rem">{esc(why)}</div></div>',
                               unsafe_allow_html=True)
                right.button(t("Open"), key=f"open_{rid}", on_click=nav.open_request, args=(rid,), icon=":material/arrow_forward:",
                             width="stretch")
        if user.role == "accountant":
            md('<div style="height:.6rem"></div>')
            with st.expander("Export extracted data (CSV for accounting software)", icon=":material/table_view:"):
                approved_only = st.checkbox("Only requests approved by an accountant", value=True,
                                            help="Recommended: only approved data should reach accounting software")
                if st.button(t("Prepare CSV export")):
                    with session_scope() as s:
                        st.session_state["csv_export"] = ps.export_csv(s, user, approved_only=approved_only).encode("utf-8-sig")
                if "csv_export" in st.session_state:
                    st.download_button("Download acora_export.csv", st.session_state["csv_export"],
                                       file_name="acora_export.csv", mime="text/csv", icon=":material/download:")
                    st.caption("Contains extracted invoice data and its verification status. Handle as confidential.")
                e1, e2 = st.columns(2)
                if e1.button("Prepare journal entries (CSV)", icon=":material/receipt_long:"):
                    with session_scope() as s:
                        st.session_state["journal_export"] = exports.export_journal_csv(s, user, approved_only=approved_only).encode("utf-8-sig")
                if e2.button("Prepare Excel workbook", icon=":material/grid_on:"):
                    with session_scope() as s:
                        st.session_state["xlsx_export"] = exports.export_xlsx(s, user, approved_only=approved_only)
                if "journal_export" in st.session_state:
                    st.download_button("Download acora_journal.csv", st.session_state["journal_export"], file_name="acora_journal.csv",
                                       mime="text/csv", icon=":material/download:")
                if "xlsx_export" in st.session_state:
                    st.download_button("Download acora_export.xlsx", st.session_state["xlsx_export"], file_name="acora_export.xlsx",
                                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", icon=":material/download:")
                st.caption("Draft accounting entries are proposals for your accounting software. ACORA never posts anything.")

    with tab_mail:
        st.caption("Clients email their documents to the firm. Import the messages here (.eml files, or fetch "
                   "from the firm mailbox if IMAP is configured). The same email is never imported twice.")
        files = st.file_uploader("Email files (.eml)", type=["eml"], accept_multiple_files=True, key="eml_files")
        if st.button("Import selected emails", disabled=not files, icon=":material/upload:"):
            total = {"imported": 0, "duplicates": 0, "unassigned": 0, "rejected": 0, "skipped": 0}
            for f in files:
                try:
                    with session_scope() as s:
                        res = mail_intake.intake_email(s, user, f.getvalue())
                    total["duplicates" if res.duplicate else "imported"] += 1
                    total["unassigned"] += bool(res.unassigned and not res.duplicate)
                    total["skipped"] += len(res.skipped)
                except mail_intake.EmailRejected as e:
                    total["rejected"] += 1
                    st.error(f"{f.name}: {e}")
            callout("ok" if not total["rejected"] else "warn", f"Imported {total['imported']} · already known {total['duplicates']} · rejected {total['rejected']}",
                    f"{total['unassigned']} from unknown senders (assign them a client), "
                    f"{total['skipped']} attachment(s) skipped (not PDF/JPG/PNG or unsafe).")
        pending = mail_intake.pending_in_drop_folder()
        st.caption(f"Workflow tools (Zapier, Power Automate...) can drop .eml files into: {mail_intake.drop_folder()}  ·  waiting: {pending}")
        if st.button("Import from the drop folder", disabled=not pending, icon=":material/drive_folder_upload:"):
            with session_scope() as s:
                summary = mail_intake.import_drop_folder(s, user)
            notify.notify(f"Drop folder: {summary}", "success" if not summary["failed"] else "warning")
            st.rerun()
        section("Mailbox")
        imap = mail_intake.imap_from_env()
        if imap is None:
            callout("info", "No mailbox configured", "Set ACORA_IMAP_HOST / USER / PASSWORD in .env to fetch new emails directly.")
        elif st.button("Fetch new emails from the mailbox", icon=":material/download:"):
            try:
                with session_scope() as s:
                    summary = mail_intake.fetch_and_import(s, user, imap)
                notify.notify(f"Mailbox fetched: {summary}", "success")
                st.rerun()
            except Exception as e:  # noqa: BLE001  never show internals
                st.error(f"Could not read the mailbox ({e.__class__.__name__}). Check the IMAP settings.")

    with tab_new:
        with session_scope() as s:
            clients = {f"{c.name} ({c.reference})": c.id for c in svc.list_clients(s, user)}
        with st.form("new_request", clear_on_submit=True):
            client_id = clients[st.selectbox("Client", list(clients))]
            subject = st.text_input("Subject")
            desc = st.text_area("Client message (French or Arabic)", height=120)
            files = st.file_uploader("Documents (PDF, JPG, PNG — max 10 MB)", type=["pdf", "jpg", "jpeg", "png"],
                                     accept_multiple_files=True)
            submitted = st.form_submit_button(t("Submit request"), type="primary", icon=":material/send:")
        if submitted:
            try:
                with session_scope() as s:
                    req = svc.create_request(s, user, client_id, subject, desc, channel="upload",
                                             files=[(f.name, f.getvalue()) for f in files])
                    ref = req.request_ref
                notify.notify(f"Request {ref} created and stored.", "success")
                st.rerun()
            except (InvalidUpload, ValueError, PermissionError) as e:
                st.error(str(e))
