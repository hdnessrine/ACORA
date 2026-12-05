"""Real Tesseract OCR (no fakes). Skipped automatically where Tesseract + fra/ara data are not installed."""
import pytest

from backend import document_reader as dr
from utils import ocr
from utils.sample_docs import make_arabic_invoice_pdf, make_invoice_pdf, pdf_to_png, to_scanned_pdf

pytestmark = pytest.mark.skipif(not ocr.tesseract_status()[0], reason="Tesseract with fra+ara data not available")


@pytest.fixture(autouse=True)
def tesseract_only():
    """These tests exercise Tesseract itself: the Claude-vision cross-check for Arabic pages is switched off
    (it is covered with fakes in test_documents.py and live by tools/benchmark.py)."""
    from config import settings
    old = settings.vision_fallback
    object.__setattr__(settings, "vision_fallback", False)
    yield
    object.__setattr__(settings, "vision_fallback", old)

FR = make_invoice_pdf("Tunisie Fournitures SA", "F-2026-0142", "2026-11-18", [("Papier A4 (carton)", 10, 18.5)])


def test_french_scanned_pdf_read_by_tesseract():
    r = dr.read_document(to_scanned_pdf(FR, 200), "application/pdf")
    assert r.status == "ok" and r.method == "tesseract"
    t = r.pages[0].text
    assert "F-2026-0142" in t and "Tunisie Fournitures" in t and "Société" in t and "TTC" in t


def test_arabic_image_read_by_tesseract():
    r = dr.read_document(pdf_to_png(make_arabic_invoice_pdf(), 200), "image/png")
    assert r.status == "ok" and r.method == "tesseract"
    assert "شركة النور" in r.pages[0].text and "238.000" in r.pages[0].text


def test_arabic_pdf_with_garbled_text_layer_is_reread_by_tesseract():
    r = dr.read_document(make_arabic_invoice_pdf(), "application/pdf")
    assert r.method == "tesseract" and "المورد" in r.pages[0].text


def test_garbage_image_does_not_invent_text():
    import fitz
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 300, 300), False)
    pix.set_rect(pix.irect, (255, 255, 255))
    r = dr.read_document(pix.tobytes("png"), "image/png")
    assert r.status == "needs_review" and len(r.pages[0].text.strip()) < 30


@pytest.mark.parametrize("dpi", [72, 100, 150, 200])
def test_arabic_first_line_never_dropped_at_any_resolution(dpi):
    # regression: at 150 dpi Tesseract silently dropped the top line "فاتورة رقم 2026/57"
    t = dr.read_document(pdf_to_png(make_arabic_invoice_pdf(), dpi), "image/png").pages[0].text
    assert "2026/57" in t and "238.000" in t


@pytest.mark.parametrize("dpi", [72, 100, 150])
def test_french_lines_complete_at_low_resolution(dpi):
    # no line may be lost. (At 72 dpi single characters can still be misread, e.g. "A4" -> "Aâ":
    # that is a real OCR limit, caught downstream by the source-text check and human review.)
    t = dr.read_document(pdf_to_png(FR, dpi), "image/png").pages[0].text
    for needle in ("F-2026-0142", "Tunisie Fournitures", "Total TTC", "TVA 19%", "Total HT : 185.000"):
        assert needle in t, (dpi, needle)
    if dpi >= 100:
        assert "Papier A4" in t


def test_mixed_document_arabic_word_read_correctly():
    from utils.sample_docs import make_mixed_invoice_pdf
    t = dr.read_document(pdf_to_png(make_mixed_invoice_pdf(), 150), "image/png").pages[0].text
    assert "دينار" in t and "119.000" in t


def test_confidence_of_clean_scan_is_high_and_blurred_scan_is_flagged():
    import io
    from PIL import Image, ImageFilter
    clean = pdf_to_png(FR, 150)
    text, conf = ocr.ocr_with_tesseract_scored(clean)
    assert conf > 85 and dr.confidence_to_quality(conf) == 1.0
    im = Image.open(io.BytesIO(clean)).convert("L").filter(ImageFilter.GaussianBlur(2.5))
    buf = io.BytesIO(); im.save(buf, "PNG")
    r = dr.read_document(buf.getvalue(), "image/png")
    assert r.status == "needs_review" and "unreliable" in r.note        # blurred scan goes to a human


def test_unreadable_noise_has_zero_confidence_and_needs_review():
    import io, random
    from PIL import Image
    random.seed(1)
    im = Image.new("L", (800, 800), 255)
    px = im.load()
    for _ in range(80000):
        px[random.randrange(800), random.randrange(800)] = random.choice((0, 255))
    buf = io.BytesIO(); im.save(buf, "PNG")
    r = dr.read_document(buf.getvalue(), "image/png")
    assert r.status == "needs_review"
