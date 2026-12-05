"""OCR backends. Tesseract (local) when installed with French+Arabic data, else Claude vision.

Both return text only; neither is trusted blindly: callers assess quality and flag for review.
"""
import io
import os
import shutil
from pathlib import Path

from config import BASE_DIR, settings

TESSERACT_LANGS = "fra+ara"
# Project-local language data (no admin rights needed). Falls back to the system tessdata if absent.
LOCAL_TESSDATA = BASE_DIR / "tessdata"


def _tess_config() -> str:
    """Point Tesseract at the project-local language data via TESSDATA_PREFIX (avoids quoting
    problems with spaces in Windows paths). Returns an empty extra-config string."""
    if LOCAL_TESSDATA.exists():
        os.environ["TESSDATA_PREFIX"] = str(LOCAL_TESSDATA)
    return ""


_DEFAULT_WINDOWS_PATHS = [r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                          r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"]


def _tesseract_binary() -> str | None:
    if settings.tesseract_cmd and Path(settings.tesseract_cmd).exists():
        return settings.tesseract_cmd
    found = shutil.which("tesseract")
    if found:
        return found
    return next((p for p in _DEFAULT_WINDOWS_PATHS if Path(p).exists()), None)


def tesseract_status() -> tuple[bool, str]:
    """(usable, explanation). Usable only if the binary exists AND French+Arabic data is installed."""
    binary = _tesseract_binary()
    if not binary:
        return False, "Tesseract is not installed."
    try:
        import pytesseract
        pytesseract.pytesseract.tesseract_cmd = binary
        langs = set(pytesseract.get_languages(config=_tess_config()))
    except Exception as e:  # noqa: BLE001
        return False, f"Tesseract could not be queried ({e.__class__.__name__})."
    missing = {"fra", "ara"} - langs
    if missing:
        return False, f"Tesseract language data missing: {', '.join(sorted(missing))}."
    return True, f"Tesseract ready ({binary})."


MIN_OCR_WIDTH = 1800   # px; below this Tesseract tends to drop whole lines
OCR_BORDER = 40        # px of white margin: lines touching the page edge are otherwise lost
# Tesseract is sensitive to the exact scale: for the same page one scale can silently drop a whole line (measured on
# Arabic invoices: the supplier line vanished at one scale and was kept at another). So every page is read at several
# scales in parallel and the most complete reading (most lines, then most characters) is kept.
OCR_WIDTHS = (1800, 2400, 3000)


def preprocess_for_ocr(image_png: bytes, width: int = MIN_OCR_WIDTH):
    """Grayscale + scale to `width` (never shrink below the source) + white border. Measured: without this,
    Tesseract silently dropped the top line of an Arabic invoice at 150 dpi and a third of a French one at 72 dpi."""
    from PIL import Image, ImageOps
    with Image.open(io.BytesIO(image_png)) as src:
        img = src.convert("L")
    target = max(width, img.width)            # never shrink a large source image
    if img.width != target:
        f = target / img.width
        img = img.resize((int(img.width * f), int(img.height * f)), Image.LANCZOS)
    return ImageOps.expand(img, border=OCR_BORDER, fill=255)


def _completeness(text: str) -> tuple[int, int]:
    return (sum(1 for ln in text.splitlines() if ln.strip()), sum(c.isalnum() for c in text))


def ocr_with_tesseract(image_png: bytes) -> str:
    return ocr_with_tesseract_scored(image_png)[0]


def ocr_with_tesseract_scored(image_png: bytes) -> tuple[str, float]:
    """(text, mean word confidence 0-100) of the MOST COMPLETE reading over several scales.
    Confidence is 0 when Tesseract found no readable word."""
    from concurrent.futures import ThreadPoolExecutor

    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = _tesseract_binary()
    cfg = _tess_config()

    def read(width: int):
        img = preprocess_for_ocr(image_png, width)
        return width, img, pytesseract.image_to_string(img, lang=TESSERACT_LANGS, config=cfg).strip()

    with ThreadPoolExecutor(max_workers=len(OCR_WIDTHS)) as pool:
        readings = list(pool.map(read, OCR_WIDTHS))
    _, img, text = max(readings, key=lambda r: _completeness(r[2]))   # ties keep the first (smallest) scale
    data = pytesseract.image_to_data(img, lang=TESSERACT_LANGS, config=cfg, output_type=pytesseract.Output.DICT)
    confs = [float(c) for c, w in zip(data["conf"], data["text"]) if w.strip() and float(c) >= 0]
    return text, (sum(confs) / len(confs) if confs else 0.0)


def ocr_with_vision(image_png: bytes) -> str:
    from backend.ai_engine import ask_claude_vision
    return ask_claude_vision(image_png, "image/png")
