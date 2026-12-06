import streamlit as st

from backend import client_service as cs
from database.database import session_scope
from frontend import nav, notify
from frontend.components import SafeHtml, chip, empty_state, esc, ledger_table, md, page_header, priority_badge, section, status_badge, timeline
from frontend.i18n import t


def render(user) -> None:
    page_header("Client files", "Every client's file: state, missing documents and history.", eyebrow="Files")
    with st.expander("New client", icon=":material/person_add:"):
        with st.form("new_client", clear_on_submit=True):
            c1, c2 = st.columns(2)
            name = c1.text_input("Client name")
            ref = c2.text_input("Reference (e.g. CLI-010)")
            email = st.text_input("Contact e-mail (used to recognise incoming emails)")
            if st.form_submit_button(t("Create client"), icon=":material/add:"):
                try:
                    with session_scope() as s:
                        cs.create_client(s, user, name, ref, email)
                    notify.notify(f"Client {ref} created.", "success")
                    st.rerun()
                except (ValueError, PermissionError) as e:
                    st.error(str(e))
    with session_scope() as s:
        files = [(f.client.id, f.client.name, f.client.reference, f.client.contact_email, dict(f.counts), f.last_activity, list(f.missing)) for f in cs.client_files(s, user)]
    if not files:
        empty_state("No client yet", "Create a client above: its file collects every request, document and decision.")
        return
    for cid, name, ref, email, counts, last, missing in files:
        with st.container(border=True):
            left, right = st.columns([6, 1.3])
            left.markdown(f'<div class="cc"><div class="meta"><span class="ref mono">{esc(ref)}</span><span>{esc(email or "no contact e-mail")}</span></div>'
                          f'<div class="subj" dir="auto">{esc(name)}</div><div style="margin-top:.4rem">'
                          f'{chip(f"{counts["in_progress"]} in progress", "info", dot=False)} {chip(f"{counts["waiting_documents"]} waiting for documents", "rev", dot=False)} '
                          f'{chip(f"{counts["waiting_validation"]} waiting for validation", "warn", dot=False)} {chip(f"{counts["done"]} done", "ok", dot=False)}</div></div>',
                          unsafe_allow_html=True)
            is_open = st.session_state.get("selected_client") == cid
            right.button(t("Close") if is_open else t("Open"), key=f"cl_{cid}", width="stretch", icon=":material/close:" if is_open else ":material/folder_open:",
                         on_click=lambda c=cid, o=is_open: st.session_state.update(selected_client=None if o else c))
    cid = st.session_state.get("selected_client")
    if cid is None:
        return
    sel = next((f for f in files if f[0] == cid), None)
    if sel is None:
        return
    section(f"File: {sel[1]}", sel[2])
    tab_r, tab_m, tab_h = st.tabs(["Requests", "Missing documents", "History"])
    with session_scope() as s:
        reqs = [(r.id, r.request_ref, r.subject, r.status, r.submitted_at, ps_prio) for r, ps_prio in
                [(r, __import__("backend.processing_service", fromlist=["x"]).priority_of(s, r)) for r in cs.client_requests(s, user, cid)]]
        hist = cs.client_history(s, user, cid)
    with tab_r:
        if not reqs:
            empty_state("No request yet", "Requests from this client appear here as soon as an email or upload arrives.")
        for rid, rref, subject, status, at, prio in reqs:
            a, b = st.columns([6, 1.3])
            a.markdown(f'<span class="mono">{esc(rref)}</span> &nbsp; <b dir="auto">{esc(subject or "(no subject)")}</b> &nbsp; {status_badge(status)} {priority_badge(*prio)}',
                       unsafe_allow_html=True)
            b.button(t("Open"), key=f"clr_{rid}", on_click=nav.open_request, args=(rid,), width="stretch")
    with tab_m:
        if sel[6]:
            md(ledger_table(["Request", "Missing"], [[SafeHtml(f'<span class="mono">{esc(r)}</span>'), ", ".join(m)] for r, m in sel[6]]))
        else:
            md('<div class="panel inset muted">No missing document for this client.</div>')
    with tab_h:
        md(timeline([("", a.replace("_", " ").capitalize(), f"{w:%Y-%m-%d %H:%M} · {ref}", f"{who.split(' (')[0]}: {d}") for w, ref, a, who, d in hist]) if hist
           else '<div class="panel inset muted">No activity yet.</div>')
