"""End-to-end agent pipeline on real (synthetic) PDFs + real DB; only the LLM is faked."""
import json

import pytest
from sqlalchemy import select

from backend import processing_service as ps
from backend import request_service as svc
from backend.security import RateLimited, pipeline_limiter
from database.models import Client, Request, VerificationResult
from tests.test_requests import s, users  # noqa: F401
from utils.sample_docs import make_invoice_pdf

LINES = [("Papier A4 (carton)", 10, 18.5), ("Toner imprimante", 2, 95.0)]
GOOD_PDF = make_invoice_pdf("Tunisie Fournitures SA", "F-2026-0142", "2026-11-18", LINES)
BAD_PDF = make_invoice_pdf("Atelier Mecanique Gafsa", "FA-8841", "2026-11-25", [("Revision camion", 1, 420.0)], ttc_override=520.0,
                       supplier_id="7654321/B/M/000")

CLASSIFY = {"language": "fr", "request_type": "invoice_verification", "objective": "Verify supplier invoice",
            "summary": "s", "required_documents": ["Supplier invoice"], "mentions_attachment": True,
            "confidence": 0.9, "needs_human_review": False, "review_reason": ""}


def f(v, q=None):
    return {"value": v, "page": 1, "quote": q or v}


def fake_llm(extract_obj):
    def llm(prompt, system):
        if "invoice data extractor" in system:
            return json.dumps(extract_obj)
        return json.dumps(CLASSIFY)
    return llm


GOOD_EXTRACT = {"supplier_name": f("Tunisie Fournitures SA"), "invoice_number": f("F-2026-0142", "FACTURE N° F-2026-0142"),
                "invoice_date": f("2026-11-18", "Date : 2026-11-18"), "currency": f("TND", "Total HT : 375.000 TND"),
                "vat_rate": f("19", "TVA 19% : 71.250 TND"), "ht": f("375.000", "Total HT : 375.000 TND"),
                "vat_amount": f("71.250", "TVA 19% : 71.250 TND"), "ttc": f("446.250", "Total TTC : 446.250 TND"),
                "supplier_id": f("1234567/A/M/000", "MF : 1234567/A/M/000")}
BAD_EXTRACT = {"supplier_name": f("Atelier Mecanique Gafsa"), "invoice_number": f("FA-8841", "FACTURE N° FA-8841"),
               "invoice_date": f("2026-11-25", "Date : 2026-11-25"), "vat_rate": f("19", "TVA 19% : 79.800 TND"),
               "ht": f("420.000", "Total HT : 420.000 TND"), "vat_amount": f("79.800", "TVA 19% : 79.800 TND"),
               "ttc": f("520.000", "Total TTC : 520.000 TND"), "supplier_id": f("7654321/B/M/000", "MF : 7654321/B/M/000")}


@pytest.fixture(autouse=True)
def reset_limiter():
    pipeline_limiter._calls.clear()


def make(s, files, subject="Facture"):
    acc, _, _ = users(s)
    c = s.scalars(select(Client).where(Client.firm_id == acc.firm_id)).first()
    r = svc.create_request(s, acc, c.id, subject, "Veuillez vérifier la facture.", files=files)
    s.commit()
    return acc, r


def test_good_invoice_end_to_end_ends_pending_review_never_approved(s):
    acc, r = make(s, [("good.pdf", GOOD_PDF)])
    row = ps.run_pipeline(s, acc, r.id, llm=fake_llm(GOOD_EXTRACT))
    s.commit()
    assert row.status == "verified"
    req = s.get(Request, r.id)
    assert req.status == "pending_review" and req.request_type == "Invoice verification"
    actions = [e.action for e in svc.recent_audit(s, acc, r.id)]
    for a in ("ai_analysis", "document_read", "extraction", "verification", "pipeline_completed"):
        assert a in actions
    assert "approved" not in actions


def test_wrong_total_detected_with_source_evidence(s):
    acc, r = make(s, [("bad.pdf", BAD_PDF)])
    row = ps.run_pipeline(s, acc, r.id, llm=fake_llm(BAD_EXTRACT))
    checks = json.loads(row.checks_json)
    assert row.status == "error"
    err = [c for c in checks if c["severity"] == "error"]
    assert err and "520" in err[0]["message"] and err[0]["code"] == "arith_total"


def test_request_without_documents_requires_correction(s):
    acc, r = make(s, [])
    row = ps.run_pipeline(s, acc, r.id, llm=fake_llm(GOOD_EXTRACT))
    assert s.get(Request, r.id).status == "requires_correction"
    assert row.status == "warning" and "no_documents" in row.checks_json


def test_same_file_sent_twice_flagged_exact_duplicate(s):
    acc, r1 = make(s, [("good.pdf", GOOD_PDF)])
    ps.run_pipeline(s, acc, r1.id, llm=fake_llm(GOOD_EXTRACT)); s.commit()
    acc, r2 = make(s, [("good_again.pdf", GOOD_PDF)], subject="Encore")
    row = ps.run_pipeline(s, acc, r2.id, llm=fake_llm(GOOD_EXTRACT))
    assert row.status == "error" and "duplicate_exact_file" in row.checks_json


def test_resent_as_scan_is_likely_duplicate_not_exact(s):
    import fitz
    from utils.sample_docs import to_scanned_pdf
    acc, r1 = make(s, [("good.pdf", GOOD_PDF)])
    ps.run_pipeline(s, acc, r1.id, llm=fake_llm(GOOD_EXTRACT)); s.commit()
    scan = to_scanned_pdf(GOOD_PDF)
    assert scan != GOOD_PDF
    text = fitz.open(stream=GOOD_PDF, filetype="pdf")[0].get_text()
    acc, r2 = make(s, [("rescan.pdf", scan)], subject="Rescan")
    row = ps.run_pipeline(s, acc, r2.id, llm=fake_llm(GOOD_EXTRACT), ocr_fn=lambda png: text)
    assert row.status == "warning"
    assert "duplicate_likely" in row.checks_json and "duplicate_exact_file" not in row.checks_json


def test_ai_failure_during_extraction_flags_human_review(s):
    acc, r = make(s, [("good.pdf", GOOD_PDF)])
    def llm(prompt, system):
        if "invoice data extractor" in system:
            raise ConnectionError("down")
        return json.dumps(CLASSIFY)
    row = ps.run_pipeline(s, acc, r.id, llm=llm)
    # AI down: the independent rule reader still extracts quoted values, but everything is flagged for a human
    assert row.status == "needs_human_review" and "rule_based_fallback" in row.checks_json
    assert s.get(Request, r.id).status == "pending_review"  # handed to a human, not silently dropped


def test_hallucinated_amount_is_caught_as_needs_review(s):
    acc, r = make(s, [("good.pdf", GOOD_PDF)])
    lie = {**GOOD_EXTRACT, "ttc": f("446.250", "Total TTC : 999.999 TND")}   # quote not in the document
    row = ps.run_pipeline(s, acc, r.id, llm=fake_llm(lie))
    assert row.status == "needs_human_review" and "ungrounded_fields" in row.checks_json


def test_pipeline_is_idempotent_and_does_not_reextract(s):
    acc, r = make(s, [("good.pdf", GOOD_PDF)])
    calls = []
    base = fake_llm(GOOD_EXTRACT)
    def llm(p, sp):
        calls.append(sp[:20]); return base(p, sp)
    ps.run_pipeline(s, acc, r.id, llm=llm); s.commit()
    n = len(calls)
    ps.run_pipeline(s, acc, r.id, llm=llm)
    assert len(calls) == n          # analysis + extraction reused


def test_process_all_and_rate_limit(s):
    acc, r1 = make(s, [("good.pdf", GOOD_PDF)])
    make(s, [("bad.pdf", BAD_PDF)], subject="Garage")
    done, failed, err = ps.process_all_unprocessed(s, acc, llm=fake_llm(GOOD_EXTRACT))
    assert (done, failed) == (2, 0)
    pipeline_limiter.max_calls = 1
    try:
        pipeline_limiter._calls.clear()
        ps.run_pipeline(s, acc, r1.id, llm=fake_llm(GOOD_EXTRACT))
        with pytest.raises(RateLimited):
            ps.run_pipeline(s, acc, r1.id, llm=fake_llm(GOOD_EXTRACT))
    finally:
        pipeline_limiter.max_calls = 40


def test_parallel_batch_is_faster_than_sequential_and_loses_nothing(s):
    import time
    from backend import request_service as svc2
    acc, r0 = make(s, [("g0.pdf", GOOD_PDF)], subject="r0")
    for i in range(1, 6):
        make(s, [(f"g{i}.pdf", make_invoice_pdf(f"Fournisseur {i}", f"N-{i}", "2026-11-18", [("x", 1, 100.0 + i)],
                                                   supplier_id=f"100000{i}/A/M/000"))], subject=f"r{i}")
    base = fake_llm(GOOD_EXTRACT)

    def slow(p, sp):
        time.sleep(0.4)                                # simulate Claude latency
        return base(p, sp)
    t = time.perf_counter()
    done, failed, err = ps.process_all_unprocessed(s, acc, llm=slow, workers=6)
    par = time.perf_counter() - t
    s.expire_all()
    assert (done, failed) == (6, 0), err
    assert all(r.status in ("pending_review",) for r in svc.list_requests(s, acc))
    assert len(s.scalars(select(VerificationResult)).all()) == 6
    # 6 requests x (analysis + extraction) x 0.4 s = ~4.8 s sequentially; parallel must be clearly faster
    assert par < 3.0, f"parallel batch took {par:.1f}s"


def test_progress_stepper_follows_the_real_state_of_a_request(s):
    from backend.progress import request_progress
    acc, r = make(s, [("good.pdf", GOOD_PDF)])
    # make() already ran nothing: only creation
    req = s.get(Request, r.id)
    st0 = {x.key: x.state for x in request_progress(s, req)}
    assert st0["received"] == "done" and st0["understood"] == "current" and st0["verified"] == "todo"
    ps.run_pipeline(s, acc, r.id, llm=fake_llm(GOOD_EXTRACT)); s.commit()
    st1 = {x.key: x.state for x in request_progress(s, s.get(Request, r.id))}
    assert st1 == {"received": "done", "understood": "done", "read": "done", "extracted": "done", "verified": "done", "decision": "current"}
    from backend import approval_manager as am
    am.decide(s, acc, r.id, "approve", "", reviewed=True); s.commit()
    assert request_progress(s, s.get(Request, r.id))[-1].state == "done"


def test_progress_marks_problems_and_missing_documents(s):
    from backend.progress import request_progress
    acc, bad = make(s, [("bad.pdf", BAD_PDF)], subject="bad")
    ps.run_pipeline(s, acc, bad.id, llm=fake_llm(BAD_EXTRACT)); s.commit()
    v = {x.key: x for x in request_progress(s, s.get(Request, bad.id))}
    assert v["verified"].state == "attention" and "1 error" in v["verified"].detail
    acc, none = make(s, [], subject="none")
    ps.run_pipeline(s, acc, none.id, llm=fake_llm(GOOD_EXTRACT)); s.commit()
    n = {x.key: x for x in request_progress(s, s.get(Request, none.id))}
    assert n["read"].state == "skipped" and n["extracted"].state == "skipped" and n["decision"].state == "attention"
