import streamlit as st

from backend import processing_service as ps
from database.database import session_scope
from frontend.components import SafeHtml, chip, empty_state, esc, ledger_table, md, page_header

ACTION_KIND = {"decision_approve": "ok", "reply_released": "ok", "login_success": "ok", "decision_reject": "err",
               "login_failed": "err", "login_locked": "err", "approval_override": "warn", "decision_request_correction": "warn",
               "ai_analysis_failed": "warn", "extraction_fallback": "warn", "decision_reopened": "warn"}


def render(user) -> None:
    page_header("Audit log", "Every action ACORA and its users take, with time and outcome. Document contents are never logged.",
                eyebrow="Traceability")
    try:
        with session_scope() as s:
            events = ps.list_audit(s, user)
            rows = [{"Time": e.created_at.strftime("%Y-%m-%d %H:%M:%S"), "Actor": e.actor, "Action": e.action,
                     "Request": e.request_id or "", "Detail": e.detail} for e in events]
    except PermissionError as e:
        st.error(str(e))
        return
    actions = sorted({r["Action"] for r in rows})
    c1, c2 = st.columns([3, 2])
    needle = c1.text_input("Search the log", placeholder="Search actor or detail", label_visibility="collapsed",
                           icon=":material/search:")
    chosen = c2.multiselect("Filter by action", actions, placeholder="Filter by action", label_visibility="collapsed")
    shown = [r for r in rows if (not chosen or r["Action"] in chosen)
             and (not needle or needle.lower() in (r["Actor"] + " " + r["Detail"] + " " + r["Action"]).lower())]
    if not rows:
        empty_state("No audit events yet", "Actions appear here as soon as someone signs in, processes a request or decides.")
        return
    md(f'<div class="small" style="margin:.4rem 0 .6rem">{len(shown)} of {len(rows)} events</div>')
    table = [[SafeHtml(f'<span class="mono">{esc(r["Time"])}</span>'), r["Actor"].split(" (")[0],
              SafeHtml(chip(r["Action"], ACTION_KIND.get(r["Action"], "neutral"), dot=False)),
              SafeHtml(f'<span class="mono">{esc(r["Request"])}</span>'), SafeHtml(f'<span dir="auto">{esc(r["Detail"])}</span>')]
             for r in shown]
    md(ledger_table(["Time", "Actor", "Action", "Request", "Detail"], table, empty="No event matches this search."))
