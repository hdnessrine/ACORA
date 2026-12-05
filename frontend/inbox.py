import streamlit as st

from backend import mail_intake
from backend import processing_service as ps
from backend import request_service as svc
from backend.demo_data import load_demo_inbox
from database.database import session_scope
from database.models import STATUS_LABELS
from frontend.components import status_badge, priority_badge
from utils.file_validator import InvalidUpload


def _open_request(rid: int) -> None:
    # Runs as a callback, i.e. before the sidebar radio is re-created, so changing "nav" is allowed.
    st.session_state["selected_request"] = rid
    st.session_state["nav"] = "Request details"


def render(user) -> None:
    st.title("Inbox")
    st.caption("Simulated incoming client messages and document uploads")
    tab_inbox, tab_mail, tab_new = st.tabs(["Incoming requests", "Import emails", "New request / upload"])

    with tab_inbox:
        c1, c2, c3 = st.columns([3, 2, 2])
        search = c1.text_input("Search", placeholder="Reference, subject or text", label_visibility="collapsed")
        label_to_key = {v: k for k, v in STATUS_LABELS.items()}
        chosen = c2.selectbox("Status", ["All statuses"] + list(STATUS_LABELS.values()), label_visibility="collapsed")
        if user.role == "accountant" and c3.button("Load demo inbox", help="Adds 4 fictitious client emails"):
            with session_scope() as s:
                n = load_demo_inbox(s, user)
            st.session_state["flash"] = f"{n} simulated messages received."
            st.rerun()
        if "flash" in st.session_state:
            st.success(st.session_state.pop("flash"))
        if st.button("▶ Process new requests (full ACORA run)",
                     help="For every new request: understand, read documents, extract data, verify"):
            with st.spinner("ACORA is processing the new requests (about a minute each)..."):
                with session_scope() as s:
                    done, failed, err = ps.process_all_unprocessed(s, user)
            st.session_state["flash"] = (f"Processed {done} request(s), {failed} failed"
                                         + (f". {err}" if err else "") + ". Review them below.")
            st.rerun()
        sort = st.radio("Sort", ["Priority", "Newest"], horizontal=True, label_visibility="collapsed")
        with session_scope() as s:
            reqs = svc.list_requests(s, user, label_to_key.get(chosen), search)
            ranked = ps.prioritized(s, reqs) if sort == "Priority" else [(r, *ps.priority_of(s, r)) for r in reqs]
            data = [(r.id, r.request_ref, r.client.name, r.subject, r.description, r.status,
                     r.submitted_at, len(r.documents), r.channel, prio, why) for r, prio, why in ranked]
        if not data:
            st.info("No requests match. Try 'Load demo inbox' or create a new request.")
        for rid, ref, client, subject, desc, status, at, ndocs, channel, prio, why in data:
            with st.container(border=True):
                a, b = st.columns([5, 1])
                a.markdown(f"**{subject or '(no subject)'}**  \n<span class='muted'>{ref} · {client} · "
                           f"{at:%Y-%m-%d %H:%M} · {channel} · 📎 {ndocs}</span>", unsafe_allow_html=True)
                b.markdown(status_badge(status) + "<br>" + priority_badge(prio, why), unsafe_allow_html=True)
                st.write(desc[:240] + ("…" if len(desc) > 240 else ""))
                st.button("Open", key=f"open_{rid}", on_click=_open_request, args=(rid,))

    if user.role == "accountant":
        with st.expander("Export extracted data (CSV for accounting software)"):
            approved_only = st.checkbox("Only requests approved by an accountant", value=True,
                                        help="Recommended: only approved data should reach accounting software")
            if st.button("Prepare CSV export"):
                with session_scope() as s:
                    st.session_state["csv_export"] = ps.export_csv(s, user, approved_only=approved_only).encode("utf-8-sig")
            if "csv_export" in st.session_state:
                st.download_button("⬇ Download acora_export.csv", st.session_state["csv_export"],
                                   file_name="acora_export.csv", mime="text/csv")
                st.caption("Contains extracted invoice data and its verification status. Handle as confidential.")

    with tab_mail:
        st.caption("Clients email their documents to the firm. Import the messages here (.eml files, or fetch "
                   "from the firm mailbox if IMAP is configured). The same email is never imported twice.")
        files = st.file_uploader("Email files (.eml)", type=["eml"], accept_multiple_files=True, key="eml_files")
        if st.button("Import selected emails", disabled=not files):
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
            st.success(f"Imported {total['imported']}, already known {total['duplicates']}, rejected {total['rejected']}. "
                       f"{total['unassigned']} from unknown senders (assign them a client), "
                       f"{total['skipped']} attachment(s) skipped (not PDF/JPG/PNG or unsafe).")
        imap = mail_intake.imap_from_env()
        if imap is None:
            st.info("No mailbox configured. Set ACORA_IMAP_HOST / USER / PASSWORD in .env to fetch new emails directly.")
        elif st.button("📥 Fetch new emails from the mailbox"):
            try:
                with session_scope() as s:
                    summary = mail_intake.fetch_and_import(s, user, imap)
                st.success(f"Mailbox fetched: {summary}")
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
            submitted = st.form_submit_button("Submit request", type="primary")
        if submitted:
            try:
                with session_scope() as s:
                    req = svc.create_request(s, user, client_id, subject, desc, channel="upload",
                                             files=[(f.name, f.getvalue()) for f in files])
                    ref = req.request_ref
                st.success(f"Request {ref} created and stored.")
            except (InvalidUpload, ValueError, PermissionError) as e:
                st.error(str(e))
