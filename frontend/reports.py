from datetime import date

import streamlit as st

from backend import reporting
from database.database import session_scope
from frontend.components import SafeHtml, empty_state, esc, ledger_table, md, meter, page_header, section, stat_card
from frontend.i18n import t


def _bars(items, key=lambda x: x[1]):
    top = max((abs(float(key(i))) for i in items), default=0) or 1
    return [[i[0], SafeHtml(f'<span class="mono">{float(key(i)):,.2f}</span>{meter(abs(float(key(i))) / top)}')] for i in items]


def render(user) -> None:
    page_header("Financial report", "Purchases, sales and VAT from the invoices ACORA extracted. Approved invoices only, unless you include pending ones.", eyebrow="Analysis")
    c1, c2, c3 = st.columns([2, 2, 3])
    start = c1.date_input("From", value=date(date.today().year, 1, 1))
    end = c2.date_input("To", value=date.today())
    pending = c3.checkbox("Include invoices still pending review", value=False)
    with session_scope() as s:
        rep = reporting.financial_report(s, user, start, end, pending)
    if not rep["currencies"]:
        empty_state("Nothing to report yet", "Approve some invoices (or include pending ones) and set the period: totals appear here.")
        return
    for cur, v in rep["currencies"].items():
        section(f"{cur}", f"{v['n_purchases']} purchase(s), {v['n_sales']} sale(s)")
        cols = st.columns(4)
        for col, (label, val, color, sub) in zip(cols, [("Purchases HT", v["purchases"]["ht"], "var(--warn)", f"VAT {v['purchases']['vat']:,.2f}"),
                                                         ("Sales HT", v["sales"]["ht"], "var(--ok)", f"VAT {v['sales']['vat']:,.2f}"),
                                                         ("VAT balance", v["vat_balance"], "var(--info)", "positive = VAT to pay"),
                                                         ("Result HT", v["result_ht"], "var(--brand)", "sales minus purchases")]):
            with col:
                stat_card(label, f"{val:,.2f}", color, sub)
        m = rep["by_month"][cur]
        md('<div class="small" style="margin:1rem 0 .4rem">By month (HT)</div>' + ledger_table(["Month", "Purchases", "Sales"], [[mo, f"{x['purchases']:,.2f}", f"{x['sales']:,.2f}"] for mo, x in m.items()], numeric={1, 2}))
        a, b, c = st.columns(3)
        a.markdown('<div class="small" style="margin:1rem 0 .4rem">Top suppliers (TTC)</div>' + ledger_table(["Supplier", "TTC"], _bars(rep["parties"][cur]["purchases"]), empty="None."), unsafe_allow_html=True)
        b.markdown('<div class="small" style="margin:1rem 0 .4rem">Top customers (TTC)</div>' + ledger_table(["Customer", "TTC"], _bars(rep["parties"][cur]["sales"]), empty="None."), unsafe_allow_html=True)
        c.markdown('<div class="small" style="margin:1rem 0 .4rem">Expenses by category (HT, AI interpretation)</div>' + ledger_table(["Category", "HT"], _bars(rep["categories"][cur]), empty="None."), unsafe_allow_html=True)
    if rep["unclassified"]:
        st.warning(f"{rep['unclassified']} invoice(s) have an unknown direction (purchase or sale) and are NOT in the totals. Open them and check.")
    st.download_button("Download the report (Excel)", reporting.report_xlsx(rep), file_name="acora_report.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", icon=":material/download:")
