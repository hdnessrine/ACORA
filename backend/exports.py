"""Exports for accounting software: invoices (CSV: see processing_service.export_csv), journal entries (CSV) and an Excel workbook.
Accountant-only, audited, approved-only by default, spreadsheet-formula safe."""
import csv
import io
from decimal import Decimal

from sqlalchemy.orm import Session

from backend import processing_service as ps
from backend import request_service as svc
from backend.accounting_entries import ACCOUNT_LABELS, propose_entry
from backend.security import require_accountant
from database.models import User

JOURNAL_COLUMNS = ["date", "journal", "piece", "account", "account_label", "label", "debit", "credit", "request_ref", "third_party",
                   "verification_status", "entry_notes"]


def _requests(s: Session, user: User, request_ids, approved_only):
    reqs = [svc.get_request(s, user, i) for i in request_ids] if request_ids else svc.list_requests(s, user)
    return [r for r in reqs if r.status == "approved"] if approved_only else reqs


def journal_rows(s: Session, user: User, request_ids=None, approved_only: bool = True) -> list[list]:
    require_accountant(user)
    rows = []
    for r in _requests(s, user, request_ids, approved_only):
        v = ps.latest_verification(s, r.id)
        for d in r.documents:
            data, _ = ps._data_of(s, d.id)
            entry = propose_entry(data) if data is not None else None
            if entry is None:
                continue
            third = (data.value("customer_name") if data.direction == "sale" else data.value("supplier_name")) or ""
            for ln in entry.lines:
                rows.append([entry.date or "", entry.journal, entry.piece or "", ln.account, ACCOUNT_LABELS.get(ln.account, ""), ln.label,
                             format(ln.debit, "f") if ln.debit else "", format(ln.credit, "f") if ln.credit else "", r.request_ref, third,
                             v.status if v else "not_verified", " ".join(entry.notes)])
    return rows


def export_journal_csv(s: Session, user: User, request_ids=None, approved_only: bool = True) -> str:
    rows = journal_rows(s, user, request_ids, approved_only)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(JOURNAL_COLUMNS)
    for row in rows:
        w.writerow([ps._safe_cell(x) for x in row])
    svc._audit(s, user, "export_journal_csv", f"{len(rows)} line(s)")
    return buf.getvalue()


def export_xlsx(s: Session, user: User, request_ids=None, approved_only: bool = True) -> bytes:
    """Excel workbook: sheet 'Invoices' (same columns as the CSV) and sheet 'Journal entries' with numeric debit/credit cells."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    invoices_csv = ps.export_csv(s, user, request_ids, approved_only=approved_only)
    wb = Workbook()
    ws = wb.active
    ws.title = "Invoices"
    for row in csv.reader(io.StringIO(invoices_csv)):
        ws.append([ps._safe_cell(x) for x in row])
    wj = wb.create_sheet("Journal entries")
    wj.append(JOURNAL_COLUMNS)
    for row in journal_rows(s, user, request_ids, approved_only):
        out = [ps._safe_cell(x) for x in row]
        for i in (6, 7):                                            # debit / credit as real numbers
            out[i] = float(Decimal(row[i])) if row[i] != "" else None
        wj.append(out)
    for sheet in (ws, wj):
        for c in sheet[1]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="17463F")
        for col in sheet.columns:
            sheet.column_dimensions[col[0].column_letter].width = min(40, max(12, max(len(str(c.value or "")) for c in col) + 2))
        sheet.freeze_panes = "A2"
    for r in wj.iter_rows(min_row=2, min_col=7, max_col=8):
        for c in r:
            c.number_format, c.alignment = "#,##0.000", Alignment(horizontal="right")
    buf = io.BytesIO()
    wb.save(buf)
    svc._audit(s, user, "export_xlsx", f"{ws.max_row - 1} invoice row(s), {wj.max_row - 1} journal line(s)")
    return buf.getvalue()
