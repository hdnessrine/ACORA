"""Hour 9 performance: realistic volume (1,000 requests, 1,500 documents). Thresholds are generous
upper bounds for a laptop; the measured times are printed with `pytest -s`."""
import json
import time
from datetime import datetime, timedelta

from sqlalchemy import select

from backend import processing_service as ps
from backend import request_service as svc
from database.models import AuditEvent, Client, Document, ExtractionRecord, Request, VerificationResult
from tests.test_requests import s, users  # noqa: F401

N = 1000


def seed(s, acc):
    c = s.scalars(select(Client).where(Client.firm_id == acc.firm_id)).first()
    now = datetime.utcnow()
    for i in range(N):
        r = Request(request_ref=f"REQ-P-{i:05d}", firm_id=acc.firm_id, client_id=c.id, subject=f"Facture {i}",
                    description="Bonjour, veuillez vérifier cette facture.", status="pending_review",
                    submitted_at=now - timedelta(hours=i))
        s.add(r); s.flush()
        for k in range(1 if i % 2 else 2):
            d = Document(request_id=r.id, original_name=f"f{i}_{k}.pdf", stored_name=f"p{i}_{k}.pdf",
                         mime_type="application/pdf", size_bytes=1000, sha256=f"{i:032d}{k:032d}")
            s.add(d); s.flush()
            s.add(ExtractionRecord(document_id=d.id, outcome="ok", data_json=json.dumps({"fields": {}, "lines": []})))
        s.add(VerificationResult(request_id=r.id, status=["verified", "warning", "error"][i % 3], checks_json="[]"))
        s.add(AuditEvent(firm_id=acc.firm_id, request_id=r.id, actor="x", action="verification", detail="d"))
    s.commit()


def timed(label, fn, limit):
    t = time.perf_counter(); out = fn(); dt = time.perf_counter() - t
    print(f"[perf] {label}: {dt * 1000:.0f} ms (limit {limit * 1000:.0f} ms)")
    assert dt < limit, f"{label} took {dt:.2f}s"
    return out


def test_large_dataset_operations_stay_fast(s):
    acc, _, _ = users(s)
    seed(s, acc)
    reqs = timed("list 1000 requests", lambda: svc.list_requests(s, acc), 3.0)
    assert len(reqs) == N
    timed("dashboard stats", lambda: svc.dashboard_stats(s, acc), 3.0)
    timed("search", lambda: svc.list_requests(s, acc, search="Facture 99"), 2.0)
    ranked = timed("priority ranking of 1000", lambda: ps.prioritized(s, reqs), 8.0)
    assert ranked[0][1] == "high"
    timed("audit log (300 rows)", lambda: ps.list_audit(s, acc), 2.0)
    csv_text = timed("CSV export of 1000 requests", lambda: ps.export_csv(s, acc), 15.0)
    assert csv_text.count("\n") >= N


def test_duplicate_check_scales_with_many_documents(s):
    from backend.duplicate_detector import DocFacts, find_duplicates
    others = [DocFacts(i, i, f"R{i}", f"f{i}", f"h{i}", f"Supplier {i % 50}", f"N-{i}", "2026-11-01", f"{i}.000") for i in range(5000)]
    cand = DocFacts(99999, 99999, "R", "new.pdf", "hx", "Supplier 7", "N-7", "2026-11-01", "7.000")
    res = timed("duplicate scan vs 5000 documents", lambda: find_duplicates(cand, others), 2.0)
    assert any("same_invoice_number_and_supplier" in m.signals for m in res)
