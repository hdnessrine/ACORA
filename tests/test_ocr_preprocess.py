"""Preprocessing is pure image code: tested everywhere, no Tesseract needed."""
import io

from PIL import Image

from utils.ocr import MIN_OCR_WIDTH, OCR_BORDER, preprocess_for_ocr


def png(w, h, color="black"):
    b = io.BytesIO()
    Image.new("RGB", (w, h), color).save(b, "PNG")
    return b.getvalue()


def test_small_image_is_upscaled_padded_and_grayscale():
    img = preprocess_for_ocr(png(600, 800))
    assert img.mode == "L" and img.width == MIN_OCR_WIDTH + 2 * OCR_BORDER
    assert img.getpixel((0, 0)) == 255          # white border added
    assert img.getpixel((img.width // 2, img.height // 2)) == 0   # content preserved


def test_large_image_not_resized_only_padded():
    img = preprocess_for_ocr(png(2400, 100))
    assert img.width == 2400 + 2 * OCR_BORDER and img.height == 100 + 2 * OCR_BORDER
