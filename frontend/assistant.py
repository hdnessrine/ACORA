from decimal import Decimal

import streamlit as st
from pydantic import ValidationError

from backend import assistant as ai
from backend import business_plan as bp
from backend.security import RateLimited
from database.database import session_scope
from frontend.components import SafeHtml, esc, ledger_table, md, page_header, section
from frontend.i18n import t


def render(user) -> None:
    page_header("Assistant", "Ask about your files, or draft a business plan. It explains and suggests; it never approves or sends anything.", eyebrow="Assistant")
    tab_chat, tab_bp = st.tabs([t("Ask a question about your files"), t("Business plan helper")])
    with tab_chat:
        hist = st.session_state.setdefault("assistant_history", [])
        for q, a in hist:
            with st.chat_message("user"):
                st.markdown(q)
            with st.chat_message("assistant"):
                st.markdown(a)
        q = st.chat_input("Ask a question about your files (e.g. which requests are waiting for documents?)")
        if q:
            try:
                with st.spinner("ACORA is looking at your files..."):
                    with session_scope() as s:
                        a = ai.answer(s, user, q, hist)
                hist.append((q, a))
                st.rerun()
            except (ValueError, RateLimited, PermissionError) as e:
                st.error(str(e))
            except Exception as e:  # noqa: BLE001
                st.error(f"The assistant is unavailable ({e.__class__.__name__}).")
        if hist and st.button("Clear the conversation", icon=":material/delete:"):
            st.session_state["assistant_history"] = []
            st.rerun()
    with tab_bp:
        st.caption("Enter the client's assumptions. The figures below are CALCULATED from them; the AI only writes the narrative and may not add numbers.")
        with st.form("bp_form"):
            c1, c2 = st.columns(2)
            name = c1.text_input("Business name")
            cur = c2.text_input("Currency", value="TND")
            activity = st.text_area("Activity", height=70)
            c3, c4 = st.columns(2)
            location = c3.text_input("Location")
            market = c4.text_input("Target market")
            n1, n2, n3, n4, n5 = st.columns(5)
            rev = n1.number_input("Year-1 revenue", min_value=0.0, value=100000.0, step=1000.0)
            gr = n2.number_input("Growth % / year", min_value=-50.0, max_value=300.0, value=10.0)
            vc = n3.number_input("Variable costs %", min_value=0.0, max_value=100.0, value=40.0)
            fx = n4.number_input("Fixed costs / year", min_value=0.0, value=30000.0, step=1000.0)
            inv = n5.number_input("Initial investment", min_value=0.0, value=0.0, step=1000.0)
            go = st.form_submit_button("Generate a draft plan", type="primary", icon=":material/auto_awesome:")
        if go:
            try:
                i = bp.PlanInputs(business_name=name, activity=activity, location=location, target_market=market, currency=cur or "TND",
                                  year1_revenue=Decimal(str(rev)), growth_pct=Decimal(str(gr)), variable_cost_pct=Decimal(str(vc)),
                                  fixed_costs_year=Decimal(str(fx)), investment=Decimal(str(inv)))
                with st.spinner("Drafting..."):
                    st.session_state["bp_result"] = (i, *bp.generate_plan(i))
            except ValidationError:
                st.error("Check the form: business name and activity are required and the numbers must be in range.")
        res = st.session_state.get("bp_result")
        if res:
            i, rows, text, source = res
            section("Financial projection", f"{i.currency}, calculated from your assumptions")
            md(ledger_table(["Year", "Revenue", "Variable costs", "Gross margin", "Fixed costs", "Operating result", "Cumulative cash"],
                            [[str(r["year"])] + [f"{r[k]:,.2f}" for k in ("revenue", "variable_costs", "gross_margin", "fixed_costs", "operating_result", "cumulative_cash")] for r in rows],
                            numeric={1, 2, 3, 4, 5, 6}))
            be = bp.break_even_revenue(i)
            md(f'<div class="small" style="margin:.5rem 0">Break-even revenue per year: <b class="mono">{be:,.2f}</b> {esc(i.currency)} · narrative by '
               f'{"AI (numbers checked against your inputs)" if source == "ai" else "standard template (AI unavailable or it added numbers)"}</div>')
            for title, body in (("Executive summary", text.executive_summary), ("Market", text.market_analysis), ("Offer", text.offer), ("Marketing", text.marketing), ("Operations", text.operations)):
                section(title)
                md(f'<div dir="auto">{esc(body)}</div>')
            for title, items in (("Risks", text.risks), ("Next steps", text.next_steps), ("Open questions", text.open_questions)):
                section(title)
                md("<ul>" + "".join(f'<li dir="auto">{esc(x)}</li>' for x in items) + "</ul>")
            st.download_button("Download the draft (Markdown)", bp.to_markdown(i, rows, text), file_name="business_plan_draft.md", mime="text/markdown", icon=":material/download:")
