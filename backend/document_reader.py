"""Reads PDFs and images into per-page text, keeping page references.

Rules: never invent text; if extraction is poor, say so and flag for human review.
Order of preference per page: embedded PDF text -> Tesseract -> Claude vision -> flag.
"""
import re
from dataclasses import dataclass, field
from typing import Callable

import fitz  # PyMuPDF

from config import settings
from utils import ocr

MIN_CHARS_FOR_TEXT_PAGE = 30   # fewer characters => treat page as scanned
MIN_QUALITY = 0.5
OcrFn = Callable[[bytes], str]


@dataclass
class PageText:
    page_number: int
    text: str
    method: str
    quality: float


@dataclass
class ReadResult:
    status: str  # ok | needs_review | failed
    method: str
    pages: list[PageText] = field(default_factory=list)
    note: str = ""

    @property
    def quality(self) -> float:
        return min((p.quality for p in self.pages), default=0.0)


def assess_quality(text: str) -> float:
    """0..1 heuristic. Low for empty text, replacement characters, [illegible] markers or symbol noise."""
    t = text.strip()
    if len(t) < MIN_CHARS_FOR_TEXT_PAGE:
        return 0.0
    letters_digits = sum(c.isalnum() or c.isspace() or c in ".,:;/-%()'\"°€$+=" for c in t)
    clean_ratio = letters_digits / len(t)
    bad = t.count("\ufffd") + 3 * len(re.findall(r"\[illegible\]", t, re.I))
    score = clean_ratio - min(0.6, bad / max(len(t), 1) * 10)
    return round(max(0.0, min(1.0, score)), 2)


def _char_class(*ranges: tuple[int, int]) -> re.Pattern:
    return re.compile("[" + "".join(f"{chr(a)}-{chr(b)}" for a, b in ranges) + "]")


_ARABIC_RE = _char_class((0x0600, 0x06FF), (0x0750, 0x077F), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))
# presentation forms, Latin Extended-B (wrong glyph mapping) and control characters
_GARBLE_RE = _char_class((0xFB50, 0xFDFF), (0xFE70, 0xFEFF), (0x0180, 0x024F), (0x01, 0x08), (0x0B, 0x0C))


def arabic_text_unreliable(text: str) -> bool:
    """Embedded Arabic text in PDFs is often stored as presentation forms / wrong glyph mappings,
    which extract as garbage. If any such marker is present we distrust the embedded text."""
    return bool(_ARABIC_RE.search(text)) and bool(_GARBLE_RE.search(text))


def confidence_to_quality(conf: float) -> float:
    """Tesseract mean word confidence -> 0..1. Measured: clean scans 91-94, a heavily blurred scan 58, noise 0.
    >=85 full quality, 60 is the review threshold (0.5), <=35 unusable."""
    return round(max(0.0, min(1.0, (conf - 35) / 50)), 2)


def _pick_ocr(ocr_fn: OcrFn | None, vision_fn: OcrFn | None, second_fn: OcrFn | None = None):
    """Choose OCR backend: explicit injected fn, else Tesseract if usable, else vision if enabled.
    Returns (fn, method, why, second_reader). The second reader (Claude vision) cross-checks ARABIC pages read
    by the real Tesseract: measured, Tesseract can drop a line or misread a digit there with high confidence."""
    if ocr_fn:
        return ocr_fn, "tesseract", "", second_fn
    usable, why = ocr.tesseract_status()
    if usable:
        return ocr.ocr_with_tesseract_scored, "tesseract", "", (second_fn or (ocr.ocr_with_vision if settings.vision_fallback else None))
    if vision_fn:
        return vision_fn, "claude_vision", why, None
    if settings.vision_fallback:
        return ocr.ocr_with_vision, "claude_vision", why, None
    return None, "", f"{why} Vision fallback is disabled.", None


_NUMBER = re.compile(r"\d{1,3}(?:[  ]\d{3})+(?:[.,]\d+)?|\d[\d.,]*\d")   # also "1 234,50"


def numbers_in(text: str) -> set[str]:
    """Numbers of 3+ digits, separators removed, so '1 234,50' and '1234.50' compare equal."""
    return {re.sub(r"\D", "", n) for n in _NUMBER.findall(text) if sum(c.isdigit() for c in n) >= 3}


def _lines(text: str) -> int:
    return sum(1 for ln in text.splitlines() if ln.strip())


def reconcile_readings(first: PageText, second_text: str) -> PageText:
    """Two independent readings of one page. Agreement on every number -> keep the more complete text.
    Any number present in only one reading -> keep the fuller text but force human review."""
    fuller = second_text if _lines(second_text) >= _lines(first.text) else first.text
    if numbers_in(first.text) != numbers_in(second_text):
        return PageText(first.page_number, fuller, "tesseract+vision", min(first.quality, 0.4))
    return PageText(first.page_number, fuller, "tesseract+vision", first.quality)


def _ocr_page(png: bytes, backend) -> PageText | None:
    fn, method, _, second = backend
    if fn is None:
        return None
    out = fn(png)
    if isinstance(out, tuple):          # (text, mean OCR confidence)
        text, conf = out
        res = PageText(0, text, method, min(assess_quality(text), confidence_to_quality(conf)))
    else:
        res = PageText(0, out, method, assess_quality(out))
    if second is not None and method == "tesseract" and _ARABIC_RE.search(res.text):
        try:
            res = reconcile_readings(res, second(png))
        except Exception:  # noqa: BLE001  second reader unavailable: keep the first reading, never fail the page
            pass
    return res


def read_document(content: bytes, mime_type: str, ocr_fn: OcrFn | None = None,
                  vision_fn: OcrFn | None = None, second_fn: OcrFn | None = None) -> ReadResult:
    """Never raises for bad documents: returns status 'failed' with an explanation instead."""
    try:
        if mime_type == "application/pdf":
            pages = _read_pdf(content, _lazy_backend(ocr_fn, vision_fn, second_fn))
        elif mime_type.startswith("image/"):
            pages = [_read_image(content, _lazy_backend(ocr_fn, vision_fn, second_fn))]
        else:
            return ReadResult("failed", "", note=f"Unsupported type {mime_type}.")
    except _Unreadable as e:
        return ReadResult("failed", "", note=str(e))
    except Exception as e:  # noqa: BLE001  OCR/vision/network problem: report, don't hide
        return ReadResult("failed", "", note=f"Reading failed ({e.__class__.__name__}). Needs human review.")

    methods = {p.method for p in pages if p.method}
    method = "mixed" if len(methods) > 1 else (next(iter(methods)) if methods else "")
    weak = [p.page_number for p in pages if p.quality < MIN_QUALITY]
    if weak:
        note = ("Pages with unreliable or missing text: " + ", ".join(map(str, weak)) +
                ". No text was invented; a human must read these pages.")
        return ReadResult("needs_review", method, pages, note)
    note = "Text transcribed by AI vision: verify against the original." if "claude_vision" in methods else ""
    return ReadResult("ok", method, pages, note)


class _Unreadable(Exception):
    pass


class _lazy_backend:
    """Resolves the OCR backend only when a scanned page is encountered (avoids useless probing)."""

    def __init__(self, ocr_fn, vision_fn, second_fn=None):
        self._args, self._resolved = (ocr_fn, vision_fn, second_fn), None

    def get(self):
        if self._resolved is None:
            self._resolved = _pick_ocr(*self._args)
        return self._resolved


def _read_pdf(content: bytes, backend: "_lazy_backend") -> list[PageText]:
    try:
        doc = fitz.open(stream=content, filetype="pdf")
    except Exception as e:  # noqa: BLE001
        raise _Unreadable("The PDF is corrupted or unreadable.") from e
    with doc:
        if doc.needs_pass:
            raise _Unreadable("The PDF is password-protected.")
        if len(doc) == 0:
            raise _Unreadable("The PDF has no pages.")
        pages: list[PageText] = []
        for i, page in enumerate(doc, start=1):
            text = page.get_text().strip()
            unreliable_arabic = arabic_text_unreliable(text)
            if len(text) >= MIN_CHARS_FOR_TEXT_PAGE and not unreliable_arabic:
                pages.append(PageText(i, text, "pdf_text", assess_quality(text)))
                continue
            # scanned page (or untrustworthy Arabic text layer): render and OCR
            res = _ocr_page(page.get_pixmap(dpi=200).tobytes("png"), backend.get())
            if res is None and unreliable_arabic:  # no OCR available: keep text but force human review
                pages.append(PageText(i, text, "pdf_text", min(0.4, assess_quality(text))))
            elif res is None:
                pages.append(PageText(i, "", "", 0.0))
            else:
                res.page_number = i
                pages.append(res)
        return pages


def _read_image(content: bytes, backend: "_lazy_backend") -> PageText:
    try:
        png = fitz.Pixmap(content).tobytes("png")  # also proves the image really decodes
    except Exception as e:  # noqa: BLE001
        raise _Unreadable("The image is corrupted or unreadable.") from e
    res = _ocr_page(png, backend.get())
    if res is None:
        return PageText(1, "", "", 0.0)
    res.page_number = 1
    return res
