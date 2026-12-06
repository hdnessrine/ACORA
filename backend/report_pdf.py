"""One-page-per-section verification report (PDF) for a request: what ACORA read, extracted and checked, and what was decided."""
import json
from datetime import datetime

import fitz

from backend import approval_manager as am
from backend import processing_service as ps
from backend import request_service as svc
from backend.financial_extractor import InvoiceData
from backend.bank_statement import is_statement_json
from backend.security import require_accountant

W, H, M = 595, 842, 48


class _Doc:
    def __init__(self):
        self.pdf, self.y, self.page = fitz.open(), M, None
        self.new()

    def new(self):
        self.page, self.y = self.pdf.new_page(width=W, height=H), M

    def line(self, text, size=10, bold=False, color=(0.1, 0.13, 0.19), gap=4, indent=0):
        font = "helv"
        for chunk in self._wrap(text, size, W - 2 * M - indent):
            if self.y > H - M:
                self.new()
            self.page.insert_text((M + indent, self.y), chunk, fontsize=size, fontname="hebo" if bold else font, color=color)
            self.y += size + gap

    def _wrap(self, text, size, width):
        words, line, out = str(text).replace("\n", " ").split(), "", []
        for w in words:
            trial = (line + " " + w).strip()
            if fitz.get_text_length(trial, fontsize=size) > width and line:
                out.append(line); line = w
            else:
                line = trial
        return out + [line] if line else out or [""]

    def rule(self):
        self.page.draw_line((M, self.y), (W - M, self.y), color=(0.78, 0.74, 0.66), width=0.6)
        self.y += 8


def _latin(s) -> str:
    return str(s or "").encode("latin-1", "replace").decode("latin-1")     # the built-in PDF font is Latin-1


def verification_report(s, user, request_id: int) -> bytes:
    require_accountant(user)
    req = svc.get_request(s, user, request_id)
    v = ps.latest_verification(s, req.id)
    d = _Doc()
    d.line("ACORA - Verification report", 18, True, (0.09, 0.27, 0.25), 8)
    d.line(f"{req.request_ref}  |  {_latin(req.subject)}", 12, True)
    d.line(f"Client: {_latin(req.client.name)} ({req.client.reference})   Status: {req.status}   Received: {req.submitted_at:%Y-%m-%d %H:%M}", 9)
    d.line("Prepared by ACORA as a draft for the accountant. ACORA never approves, pays or files anything.", 8, color=(0.4, 0.4, 0.45), gap=8)
    d.rule()
    d.line("1. Documents used", 12, True)
    for doc in req.documents:
        d.line(f"- {_latin(doc.original_name)}  ({doc.size_bytes // 1024} KB, SHA-256 {doc.sha256[:16]}...)", 9, indent=8)
    d.rule()
    d.line("2. Verification result", 12, True)
    if v is None:
        d.line("Not verified yet.", 10)
    else:
        d.line(f"Overall: {v.status.replace('_', ' ').upper()}  (verified {v.created_at:%Y-%m-%d %H:%M})", 10, True)
        for c in sorted(json.loads(v.checks_json), key=lambda c: {"error": 0, "warning": 1, "info": 2, "ok": 3}[c["severity"]]):
            d.line(f"[{c['severity'].upper()}] {_latin(c['message'])}", 9, indent=8, color={"error": (0.7, 0.15, 0.12), "warning": (0.55, 0.34, 0)}.get(c["severity"], (0.1, 0.13, 0.19)))
    d.rule()
    d.line("3. Extracted data (with source)", 12, True)
    for doc in req.documents:
        rec = ps.latest_extraction(s, doc.id)
        if rec is None or rec.outcome != "ok" or is_statement_json(rec.data_json):
            d.line(f"{_latin(doc.original_name)}: " + ("bank statement or not extracted" if rec else "not extracted"), 9, indent=8)
            continue
        data, _ = ps._data_of(s, doc.id)
        d.line(f"{_latin(doc.original_name)}  [{data.direction}, {data.document_type}]", 10, True, indent=8)
        for key, f in data.fields.items():
            if f.value:
                d.line(f"{key}: {_latin(f.value)}   (page {f.page or '-'}; \"{_latin((f.quote or '')[:70])}\"; {'matches' if f.grounded else 'NOT FOUND IN TEXT'})", 8, indent=18)
    corr = ps.list_corrections(s, user, req.id)
    if corr:
        d.rule()
        d.line("4. Corrections made by accountants", 12, True)
        for c in corr:
            d.line(f"{c.created_at:%Y-%m-%d %H:%M} {_latin(c.by_name.split(' (')[0])}: {c.field} {_latin(c.old_value)} -> {_latin(c.new_value)}  ({_latin(c.reason)})", 8, indent=8)
    hist = am.history(s, user, req.id)
    d.rule()
    d.line("5. Decisions", 12, True)
    for h in hist or []:
        d.line(f"{h.decided_at:%Y-%m-%d %H:%M} {_latin(h.decided_by_name.split(' (')[0])}: {h.decision}" + (f" - {_latin(h.comment)}" if h.comment else ""), 9, indent=8)
    if not hist:
        d.line("No decision yet.", 9, indent=8)
    d.line(f"Generated {datetime.now():%Y-%m-%d %H:%M} by {_latin(user.name.split(' (')[0])}", 8, color=(0.4, 0.4, 0.45))
    svc._audit(s, user, "report_downloaded", "verification report generated", req)
    return d.pdf.tobytes()
