from datetime import datetime

import streamlit as st

from frontend.i18n import t

from backend import processing_service as ps
from backend import request_service as svc
from database.database import session_scope
from database.models import STATUS_LABELS
from frontend import nav
from frontend.components import (SafeHtml, chip, empty_state, esc, ledger_table, md, page_header, principle, priority_badge,
                                 section, stat_card, status_badge)


def _greeting(name: str) -> str:
    h = datetime.now().hour
    part = "Good morning" if h < 12 else ("Good afternoon" if h < 18 else "Good evening")
    return f"{t(part)}, {name.split()[0]}"


def render(user) -> None:
    page_header(_greeting(user.name), f"{user.firm.name} · {datetime.now():%A %d %B %Y}", eyebrow="Overview")
    with session_scope() as s:
        stats = svc.dashboard_stats(s, user)
        reqs = svc.list_requests(s, user)
        queue = [(r.id, r.request_ref, r.subject, r.client.name, r.status, prio, why)
                 for r, prio, why in ps.prioritized(s, reqs) if r.status not in ("approved", "rejected")][:4]
        latest = [(r.request_ref, r.client.name, r.subject, r.status, r.submitted_at) for r in reqs[:8]]
        imp = ps.impact_stats(s, user)

    items = [("Total requests", stats["total"], "var(--sky)", "all time"),
             ("Pending", stats["pending"], "var(--sun)", "awaiting a decision"),
             ("Processed", stats["processed"], "var(--teal)", "analysed by ACORA"),
             ("Needs attention", stats["attention"], "var(--coral)", "corrections, rejections"),
             ("Approved", stats["approved"], "var(--leaf)", "released by you")]
    for col, (i, (label, value, color, sub)) in zip(st.columns(5), enumerate(items)):
        with col:
            stat_card(label, value, color, sub, delay=i * 50)

    if not stats["total"]:
        section("Getting started")
        empty_state("Your desk is empty", "Clients email their documents to the firm. Bring a few in and let ACORA prepare them.",
                    ["Connect your mailbox in Settings (or import .eml files / upload documents in the Inbox).",
                     "Each e-mail with documents becomes a request, processed automatically. You can also click “Process new requests”.",
                     "Open a request, check the figures against their source, then approve, reject or send it back."])
    else:
        if queue:
            section("Your queue", "highest priority first")
            for col, (rid, ref, subject, client, status, prio, why) in zip(st.columns(len(queue)), queue):
                with col, st.container(border=True):
                    md(f'<div class="pri-{prio}"></div><div class="rc"><div class="meta"><span class="ref mono">{esc(ref)}</span></div>'
                       f'<div class="subj">{esc(subject or "(no subject)")}</div><div class="meta">{esc(client)}</div>'
                       f'{priority_badge(prio, why)} {status_badge(status)}<div class="why" style="margin-top:.4rem">{esc(why)}</div></div>')
                    st.button(t("Open"), key=f"qopen_{rid}", on_click=nav.open_request, args=(rid,), icon=":material/arrow_forward:")
        if imp["documents"]:
            section("Agent time", "measured, with an assumed manual baseline")
            md(f'<div class="panel rise"><div style="display:flex;gap:2.6rem;flex-wrap:wrap;align-items:flex-end">'
               f'<div><div class="small">ACORA (measured)</div><div class="fig" style="font-size:1.9rem;font-weight:500">{imp["machine_minutes"]:g} min</div>'
               f'<div class="small">{imp["documents"]} document(s) · {imp["requests"]} request(s)</div></div>'
               f'<div><div class="small">By hand (assumed {imp["manual_minutes_per_doc"]:g} min / document)</div>'
               f'<div class="fig" style="font-size:1.9rem;font-weight:500">~{imp["assumed_manual_minutes"]:g} min</div></div>'
               f'<div><div class="small">Estimated time saved</div><div class="fig" style="font-size:1.9rem;font-weight:500;color:var(--brand)">'
               f'~{imp["assumed_saved_minutes"]:g} min</div></div></div>'
               '<div class="small" style="margin-top:.8rem">An estimate: the manual duration is an assumption you can change '
               '(ACORA_MANUAL_MINUTES_PER_DOC) until a pilot measures it.</div></div>')
        section("Latest requests")
        rows = [[SafeHtml(f'<span class="mono">{esc(ref)}</span>'), client, SafeHtml(f'<span dir="auto">{esc(subject)}</span>'),
                 SafeHtml(status_badge(status)), SafeHtml(f'<span class="mono">{at:%Y-%m-%d %H:%M}</span>')]
                for ref, client, subject, status, at in latest]
        md(ledger_table(["Request", "Client", "Subject", "Status", "Received"], rows))
    principle("ACORA assists only. It never approves invoices, pays, or files anything: every sensitive action requires an "
              "accountant’s explicit approval.")
