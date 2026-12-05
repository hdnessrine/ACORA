"""Hour 4 tests: document reading. OCR/vision are injected fakes (no network); real runs are separate."""
import fitz
import pytest
from sqlalchemy import select

from backend import analysis_service as an
from backend import document_reader as dr
from backend import request_service as svc
from database.models import Client, DocumentPage
from tests.test_requests import PDF, s, users  # noqa: F401
from utils import ocr
from utils.sample_docs import (make_arabic_invoice_pdf, make_invoice_pdf, make_mixed_invoice_pdf, pdf_to_png,
                               to_scanned_pdf)

FR_TEXT = "FACTURE N° F-1 Fournisseur Test Date : 2026-11-01 Total HT : 100.000 TND TVA 19% : 19.000 Total TTC : 119.000"


def fake_ocr(text=FR_TEXT):
    return lambda png: text


def boom(png):
    raise ConnectionError("vision down")


def test_text_pdf_read_without_ocr_and_keeps_page_numbers():
    two = fitz.open()
    for i in (1, 2):
        two.new_page().insert_text((50, 80), f"Page {i} " + FR_TEXT, fontsize=9)
    r = dr.read_document(two.tobytes(), "application/pdf", ocr_fn=boom)  # OCR must NOT be called
    assert r.status == "ok" and r.method == "pdf_text"
    assert [p.page_number for p in r.pages] == [1, 2] and "Page 2" in r.pages[1].text


def test_scanned_pdf_uses_ocr():
    r = dr.read_document(to_scanned_pdf(PDF), "application/pdf", ocr_fn=fake_ocr())
    assert r.status == "ok" and r.method == "tesseract" and "FACTURE" in r.pages[0].text


def test_image_uses_ocr():
    r = dr.read_document(pdf_to_png(PDF), "image/png", ocr_fn=fake_ocr())
    assert r.status == "ok" and r.pages[0].page_number == 1


def test_vision_fallback_flagged_for_verification(monkeypatch):
    monkeypatch.setattr(ocr, "tesseract_status", lambda: (False, "not installed"))
    r = dr.read_document(pdf_to_png(PDF), "image/png", vision_fn=fake_ocr())
    assert r.status == "ok" and r.method == "claude_vision" and "verify" in r.note.lower()


def test_arabic_text_layer_is_distrusted_and_reread():
    ar = make_arabic_invoice_pdf()
    assert dr.arabic_text_unreliable(fitz.open(stream=ar, filetype="pdf")[0].get_text())
    r = dr.read_document(ar, "application/pdf", ocr_fn=fake_ocr("المورد: شركة النور 238.000 دينار الأداء 19% فاتورة"))
    assert r.method == "tesseract" and "شركة" in r.pages[0].text


def test_arabic_without_any_ocr_is_flagged_not_trusted(monkeypatch):
    monkeypatch.setattr(dr, "_pick_ocr", lambda *a: (None, "", "no ocr", None))
    r = dr.read_document(make_arabic_invoice_pdf(), "application/pdf")
    assert r.status == "needs_review" and r.quality <= 0.4


def test_mixed_french_arabic_pdf_text_layer_checked():
    r = dr.read_document(make_mixed_invoice_pdf(), "application/pdf", ocr_fn=fake_ocr(FR_TEXT + " المجموع 119.000 دينار"))
    assert r.status == "ok" and "119.000" in r.pages[0].text


def test_blank_scan_without_ocr_needs_review_and_no_invented_text(monkeypatch):
    monkeypatch.setattr(dr, "_pick_ocr", lambda *a: (None, "", "no ocr", None))
    r = dr.read_document(to_scanned_pdf(PDF), "application/pdf")
    assert r.status == "needs_review" and r.pages[0].text == ""


def test_ocr_returns_garbage_or_empty_needs_review():
    for bad in ("", "\ufffd\ufffd\ufffd ### ??? [illegible] [illegible] \ufffd\ufffd\ufffd\ufffd"):
        r = dr.read_document(to_scanned_pdf(PDF), "application/pdf", ocr_fn=fake_ocr(bad))
        assert r.status == "needs_review"


def test_ocr_backend_failure_reported_as_failed():
    r = dr.read_document(to_scanned_pdf(PDF), "application/pdf", ocr_fn=boom)
    assert r.status == "failed" and "human review" in r.note


@pytest.mark.parametrize("content,mime", [(b"%PDF-1.4 garbage", "application/pdf"), (b"\x89PNG\r\n\x1a\nxx", "image/png"),
                                          (b"xx", "text/plain")])
def test_corrupt_or_unsupported_does_not_crash(content, mime):
    assert dr.read_document(content, mime, ocr_fn=fake_ocr()).status == "failed"


def test_password_protected_pdf_failed():
    d = fitz.open(); d.new_page()
    enc = d.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")
    r = dr.read_document(enc, "application/pdf", ocr_fn=fake_ocr())
    assert r.status == "failed" and "password" in r.note.lower()


def test_quality_assessment():
    assert dr.assess_quality(FR_TEXT) > 0.9
    assert dr.assess_quality("ab") == 0.0
    assert dr.assess_quality("\ufffd" * 60) < 0.5


def test_tesseract_status_reports_missing(monkeypatch):
    monkeypatch.setattr(ocr, "_tesseract_binary", lambda: None)
    ok, why = ocr.tesseract_status()
    assert not ok and "not installed" in why


# ---- service level -----------------------------------------------------------------------
def _req(s, files):
    acc, _, other = users(s)
    c = s.scalars(select(Client).where(Client.firm_id == acc.firm_id)).first()
    r = svc.create_request(s, acc, c.id, "F", "d", files=files)
    s.commit()
    return acc, other, r


def test_service_stores_pages_audits_without_text_and_is_idempotent(s):
    acc, _, r = _req(s, [("f.pdf", PDF)])
    rows = an.read_request_documents(s, acc, r.id)
    s.commit()
    assert rows[0].status == "ok" and s.scalars(select(DocumentPage)).first().page_number == 1
    audit = [e for e in svc.recent_audit(s, acc, r.id) if e.action == "document_read"]
    assert len(audit) == 1 and "Fournisseur" not in audit[0].detail and "TND" not in audit[0].detail
    an.read_request_documents(s, acc, r.id)
    assert len([e for e in svc.recent_audit(s, acc, r.id) if e.action == "document_read"]) == 1  # skipped


def test_service_retries_documents_that_needed_review(s, monkeypatch):
    acc, _, r = _req(s, [("scan.pdf", to_scanned_pdf(PDF))])
    monkeypatch.setattr(dr, "_pick_ocr", lambda o=None, v=None, sec=None: (o, "tesseract", "", None) if o else (None, "", "no ocr", None))
    assert an.read_request_documents(s, acc, r.id)[0].status == "needs_review"
    s.commit()
    assert an.read_request_documents(s, acc, r.id, ocr_fn=fake_ocr())[0].status == "ok"


def test_other_firm_cannot_read_documents(s):
    from backend.security import PermissionDenied
    _, other, r = _req(s, [("f.pdf", PDF)])
    with pytest.raises(PermissionDenied):
        an.read_request_documents(s, other, r.id)


def test_confidence_mapping_is_monotonic_and_bounded():
    q = [dr.confidence_to_quality(c) for c in (0, 35, 60, 85, 100)]
    assert q == [0.0, 0.0, 0.5, 1.0, 1.0] and q == sorted(q)


def test_tuple_ocr_result_uses_the_lower_of_text_and_confidence_quality():
    r = dr.read_document(to_scanned_pdf(PDF), "application/pdf", ocr_fn=lambda png: (FR_TEXT, 50.0))
    assert r.status == "needs_review" and r.pages[0].quality < 0.5
    r2 = dr.read_document(to_scanned_pdf(PDF), "application/pdf", ocr_fn=lambda png: (FR_TEXT, 92.0))
    assert r2.status == "ok"


# ---- second reader for Arabic pages (Tesseract can silently drop a line / misread a digit there) ----
AR_TESS = "التاريخ: 20-11-2026\nالمجموع دون احتساب الأداء: 890.655 دينار\nالمجموع مع احتساب الأداء: 464.879 دينار"
AR_VISION = "المورد: شركة قرطاج للخدمات\nالتاريخ: 20-11-2026\nالمجموع دون احتساب الأداء: 390.655 دينار\nالمجموع مع احتساب الأداء: 464.879 دينار"


def test_numbers_in_ignores_formatting_and_short_numbers():
    assert dr.numbers_in("Total 1 234,50 TND, TVA 19%, n° 7, 390.655") == {"123450", "390655"}


def test_arabic_page_two_readings_disagree_on_a_number_goes_to_human_review():
    r = dr.read_document(to_scanned_pdf(PDF), "application/pdf", ocr_fn=lambda png: (AR_TESS, 95.0),
                         second_fn=lambda png: AR_VISION)
    p = r.pages[0]
    assert r.status == "needs_review" and p.method == "tesseract+vision" and p.quality <= 0.4
    assert "شركة قرطاج" in p.text and "390.655" in p.text          # the fuller (vision) reading is kept for the human


def test_arabic_page_two_readings_agree_keeps_the_more_complete_text_and_is_ok():
    agreeing = AR_VISION.replace("390.655", "890.655")
    r = dr.read_document(to_scanned_pdf(PDF), "application/pdf", ocr_fn=lambda png: (AR_TESS, 95.0), second_fn=lambda png: agreeing)
    assert r.status == "ok" and "شركة قرطاج" in r.pages[0].text                 # recovered the dropped supplier line


def test_second_reader_not_used_for_latin_pages_and_failures_are_harmless():
    calls = []
    def second(png): calls.append(1); return "x"
    dr.read_document(to_scanned_pdf(PDF), "application/pdf", ocr_fn=lambda png: (FR_TEXT, 95.0), second_fn=second)
    assert calls == []                                                          # no extra AI call for French pages
    def boom(png): raise ConnectionError("down")
    r = dr.read_document(to_scanned_pdf(PDF), "application/pdf", ocr_fn=lambda png: (AR_TESS, 95.0), second_fn=boom)
    assert r.status == "ok" and r.pages[0].method == "tesseract"                # keeps Tesseract's reading
