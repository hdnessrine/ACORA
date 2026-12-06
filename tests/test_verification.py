"""Hour 6: arithmetic, missing info, inconsistencies, uncertainty statuses."""
from datetime import date
from decimal import Decimal

from backend.duplicate_detector import DocFacts
from backend.financial_extractor import FieldResult, InvoiceData, LineResult
from backend.verification_engine import (DocInput, arithmetic_checks, date_checks, missing_info_checks,
                                         overall_status, verify_documents)


def inv(grounded=True, lines=None, **vals):
    base = dict(supplier_name="Tunisie Fournitures SA", invoice_number="F-1", invoice_date="2026-11-18",
                currency="TND", vat_rate="19", ht="375.000", vat_amount="71.250", ttc="446.250", supplier_id="123")
    base.update(vals)
    d = InvoiceData()
    for k in ("supplier_name supplier_id invoice_number invoice_date due_date description currency vat_rate ht "
              "vat_amount ttc").split():
        v = base.get(k)
        d.fields[k] = FieldResult(value=v, raw=v, page=1 if v else None, quote=v, grounded=bool(v) and grounded)
    d.lines = lines or []
    return d


def doc_input(name="a.pdf", data=None, read="ok", i=1, sha=None):
    data = data if data is not None else inv()
    return DocInput(name, DocFacts(i, i, f"REQ-{i}", name, sha or f"h{i}", data.value("supplier_name"),
                                   data.value("invoice_number"), data.value("invoice_date"), data.value("ttc")),
                    read, data)


def codes(checks, sev=None):
    return {c.code for c in checks if sev is None or c.severity == sev}


def test_correct_invoice_is_verified():
    r = verify_documents([doc_input()], [], today=date(2026, 12, 5))
    assert r.status == "verified" and not codes(r.checks, "error") and "arith_total" in codes(r.checks, "ok")


def test_wrong_ttc_is_error_not_fraud():
    r = verify_documents([doc_input(data=inv(ttc="520.000"))], [], today=date(2026, 12, 5))
    assert r.status == "error" and "arith_total" in codes(r.checks, "error")
    assert not any("fraud" in c.message.lower() for c in r.checks)


def test_rounding_within_tolerance_passes_and_beyond_fails():
    assert "arith_total" in codes(arithmetic_checks("a", inv(ttc="446.255")), "ok")           # diff 0.005 <= 0.01
    assert "arith_total" in codes(arithmetic_checks("a", inv(ttc="446.300")), "error")        # diff 0.05
    assert "arith_total" in codes(arithmetic_checks("a", inv(ttc="446.300"), tol=Decimal("0.1")), "ok")


def test_vat_rate_vs_amount():
    assert "vat_rate_match" in codes(arithmetic_checks("a", inv(vat_amount="80.000", ttc="455.000")), "error")


def test_unusual_vat_rate_warns():
    assert "vat_rate_unusual" in codes(arithmetic_checks("a", inv(vat_rate="21", vat_amount="78.750", ttc="453.750")), "warning")


def test_line_items_checks():
    ok = [LineResult("a", "10", "18.5", "185", 1, "q", True), LineResult("b", "2", "95", "190", 1, "q", True)]
    assert "lines_vs_ht" in codes(arithmetic_checks("a", inv(lines=ok)), "ok")
    bad_sum = [LineResult("a", "10", "18.5", "185", 1, "q", True)]
    assert "lines_vs_ht" in codes(arithmetic_checks("a", inv(lines=bad_sum)), "error")
    bad_line = [LineResult("a", "10", "18.5", "190", 1, "q", True), LineResult("b", "2", "95", "185", 1, "q", True)]
    assert "line_arith" in codes(arithmetic_checks("a", inv(lines=bad_line)), "error")


def test_missing_info_detected_and_totals_not_invented():
    r = verify_documents([doc_input(data=inv(invoice_number=None, invoice_date=None, vat_amount=None,
                                             vat_rate=None, ttc=None))], [], today=date(2026, 12, 5))
    c = codes(r.checks, "warning")
    assert {"missing_invoice_number", "missing_invoice_date", "missing_ttc", "missing_vat"} <= c
    assert "arith_total" not in codes(r.checks)  # cannot verify what is missing
    assert r.status == "warning"


def test_date_checks():
    assert "date_future" in codes(date_checks("a", inv(invoice_date="2027-01-01"), date(2026, 12, 5)), "warning")
    assert "date_due_before_invoice" in codes(date_checks("a", inv(due_date="2026-11-01"), date(2026, 12, 5)), "error")
    assert "date_old" in codes(date_checks("a", inv(invoice_date="2024-01-01"), date(2026, 12, 5)), "info")


def test_unreliable_read_and_ungrounded_force_human_review_over_errors():
    r = verify_documents([doc_input(data=inv(ttc="520.000"), read="needs_review")], [], today=date(2026, 12, 5))
    assert r.status == "needs_human_review"
    r2 = verify_documents([doc_input(data=inv(grounded=False))], [], today=date(2026, 12, 5))
    assert r2.status == "needs_human_review" and "ungrounded_fields" in codes(r2.checks)


def test_extraction_unavailable_needs_human_review():
    d = DocInput("a.pdf", DocFacts(1, 1, "R", "a.pdf", "h"), "ok", None, "AI timed out")
    assert verify_documents([d], []).status == "needs_human_review"


def test_injection_flag_needs_review():
    d = inv()
    d.injection_suspected = True
    assert verify_documents([doc_input(data=d)], [], today=date(2026, 12, 5)).status == "needs_human_review"


def test_duplicate_against_other_request_is_warning_and_exact_is_error():
    other = DocFacts(99, 99, "REQ-9", "old.pdf", "zzz", "Tunisie Fournitures SA", "F-1", "2026-11-18", "446.250")
    r = verify_documents([doc_input()], [other], today=date(2026, 12, 5))
    assert r.status == "warning" and "duplicate_likely" in codes(r.checks, "warning") and r.duplicates["a.pdf"]
    exact = DocFacts(98, 98, "REQ-8", "same.pdf", "h1")
    r2 = verify_documents([doc_input()], [exact], today=date(2026, 12, 5))
    assert "duplicate_exact_file" in codes(r2.checks, "error")


def test_conflicts_between_documents():
    a = doc_input("a.pdf", inv(), i=1)
    b = doc_input("b.pdf", inv(supplier_name="Atelier Gafsa", ttc="520.000"), i=2)
    r = verify_documents([a, b], [], today=date(2026, 12, 5))
    assert "supplier_conflict" in codes(r.checks, "warning") and "total_conflict" in codes(r.checks, "error")


def test_no_documents_warns_and_status_precedence():
    assert verify_documents([], []).status == "warning"
    assert overall_status([]) == "verified"


def test_invoice_addressed_to_another_company_is_flagged():
    from backend.verification_engine import party_checks
    d = inv(); d.fields["customer_name"] = FieldResult(value="Autre Société SA", raw="Autre Société SA", page=1, quote="x", grounded=True)
    assert "party_mismatch" in codes(party_checks("a.pdf", d, "Société Sahara Import SARL"), "warning")
    d.fields["customer_name"] = FieldResult(value="SOCIETE SAHARA IMPORT S.A.R.L.", raw="x", page=1, quote="x", grounded=True)
    assert party_checks("a.pdf", d, "Société Sahara Import SARL") == []                 # same company, different spelling
    sale = inv(supplier_name="Boulangerie El Amel"); sale.direction = "sale"
    assert "party_mismatch" in codes(party_checks("a.pdf", sale, "Société Sahara Import SARL"), "warning")
    assert party_checks("a.pdf", inv(), None) == []
