"""Financial reports and expense/revenue analysis from the extracted invoices (approved by default; pending optional).
Totals are per currency. Documents whose direction is unknown are counted but NOT added to any total."""
import io
from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from backend import processing_service as ps
from backend import request_service as svc
from backend.financial_extractor import parse_amount, parse_date
from backend.security import require_accountant
from database.models import User

Z = Decimal(0)


def _amt(data, key) -> Decimal:
    v = parse_amount(data.value(key)) if data.value(key) else None
    return v if v is not None else Z


def financial_report(s: Session, user: User, date_from: date | None = None, date_to: date | None = None, include_pending: bool = False) -> dict:
    require_accountant(user)
    statuses = ("approved", "pending_review") if include_pending else ("approved",)
    cur: dict = defaultdict(lambda: {"purchases": defaultdict(lambda: Z), "sales": defaultdict(lambda: Z), "n_purchases": 0, "n_sales": 0})
    by_month: dict = defaultdict(lambda: defaultdict(lambda: {"purchases": Z, "sales": Z}))
    parties: dict = defaultdict(lambda: {"purchases": defaultdict(lambda: Z), "sales": defaultdict(lambda: Z)})
    cats: dict = defaultdict(lambda: defaultdict(lambda: Z))
    unclassified = docs = 0
    for r in svc.list_requests(s, user):
        if r.status not in statuses:
            continue
        for d in r.documents:
            data, _ = ps._data_of(s, d.id)
            if data is None or data.document_type not in ("invoice", "credit_note") or not data.value("ttc"):
                continue
            when = parse_date(data.value("invoice_date")) or r.submitted_at.date()
            if (date_from and when < date_from) or (date_to and when > date_to):
                continue
            docs += 1
            if data.direction not in ("purchase", "sale"):
                unclassified += 1
                continue
            sign = -1 if data.document_type == "credit_note" else 1
            kind = "purchases" if data.direction == "purchase" else "sales"
            c = data.value("currency") or "TND"
            ht, vat, ttc = (sign * abs(_amt(data, k)) for k in ("ht", "vat_amount", "ttc"))
            cur[c][kind]["ht"] += ht; cur[c][kind]["vat"] += vat; cur[c][kind]["ttc"] += ttc; cur[c]["n_" + kind] += 1
            by_month[c][when.strftime("%Y-%m")][kind] += ht
            parties[c][kind][(data.value("supplier_name") if kind == "purchases" else data.value("customer_name")) or "(unknown)"] += ttc
            if kind == "purchases":
                cats[c][data.category or "(uncategorised)"] += ht
    out = {"currencies": {}, "by_month": {}, "parties": {}, "categories": {}, "documents": docs, "unclassified": unclassified,
           "include_pending": include_pending}
    for c, v in cur.items():
        p, sl = v["purchases"], v["sales"]
        out["currencies"][c] = {"purchases": {k: p[k] for k in ("ht", "vat", "ttc")}, "sales": {k: sl[k] for k in ("ht", "vat", "ttc")},
                                "n_purchases": v["n_purchases"], "n_sales": v["n_sales"],
                                "vat_balance": sl["vat"] - p["vat"],          # collected - deductible: > 0 = VAT to pay
                                "result_ht": sl["ht"] - p["ht"]}
        out["by_month"][c] = {m: dict(x) for m, x in sorted(by_month[c].items())}
        out["parties"][c] = {k: sorted(parties[c][k].items(), key=lambda kv: -abs(kv[1]))[:8] for k in ("purchases", "sales")}
        out["categories"][c] = sorted(cats[c].items(), key=lambda kv: -kv[1])[:8]
    svc._audit(s, user, "report_generated", f"{docs} document(s), pending {'included' if include_pending else 'excluded'}")
    return out


def report_xlsx(rep: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.append(["Currency", "Purchases HT", "Purchases VAT", "Purchases TTC", "Sales HT", "Sales VAT", "Sales TTC", "VAT balance (to pay if > 0)", "Result HT (sales - purchases)"])
    for c, v in rep["currencies"].items():
        ws.append([c] + [float(v["purchases"][k]) for k in ("ht", "vat", "ttc")] + [float(v["sales"][k]) for k in ("ht", "vat", "ttc")] + [float(v["vat_balance"]), float(v["result_ht"])])
    m = wb.create_sheet("By month")
    m.append(["Currency", "Month", "Purchases HT", "Sales HT"])
    for c, months in rep["by_month"].items():
        for month, x in months.items():
            m.append([c, month, float(x["purchases"]), float(x["sales"])])
    p = wb.create_sheet("By supplier-customer")
    p.append(["Currency", "Type", "Name", "Total TTC"])
    for c, d in rep["parties"].items():
        for kind in ("purchases", "sales"):
            for name, tot in d[kind]:
                p.append([c, kind, str(name).lstrip("=+-@"), float(tot)])
    k = wb.create_sheet("By category")
    k.append(["Currency", "Category (AI interpretation)", "Purchases HT"])
    for c, items in rep["categories"].items():
        for name, tot in items:
            k.append([c, str(name).lstrip("=+-@"), float(tot)])
    for sh in wb:
        for cell in sh[1]:
            cell.font, cell.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="17463F")
        sh.freeze_panes = "A2"
        for col in sh.columns:
            sh.column_dimensions[col[0].column_letter].width = 22
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
