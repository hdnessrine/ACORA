"""Upload validation: extension + magic bytes + size, and safe server-side filenames."""
import hashlib
import uuid
from dataclasses import dataclass
from pathlib import Path

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED = {
    ".pdf": ("application/pdf", (b"%PDF-",)),
    ".jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
}


class InvalidUpload(ValueError):
    pass


@dataclass
class ValidatedFile:
    original_name: str
    stored_name: str
    mime_type: str
    size_bytes: int
    sha256: str
    content: bytes


def validate_upload(filename: str, content: bytes) -> ValidatedFile:
    # Only the extension of the client-supplied name is used; the stored name is generated.
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED:
        raise InvalidUpload(f"File type '{ext or 'none'}' not allowed (PDF, JPG, PNG only).")
    if not content:
        raise InvalidUpload("File is empty.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise InvalidUpload(f"File exceeds {MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.")
    mime, signatures = ALLOWED[ext]
    if not content.startswith(signatures):
        raise InvalidUpload("File content does not match its extension.")
    if ext == ".pdf":
        head = content.lower()
        for marker in (b"/javascript", b"/js ", b"/js\n", b"/launch", b"/embeddedfile", b"/openaction"):
            if marker in head:
                raise InvalidUpload("PDF contains active or embedded content (scripts/attachments) and was rejected.")
    safe_original = Path(filename).name[:200]  # strips any directory part (path traversal)
    return ValidatedFile(
        original_name=safe_original,
        stored_name=f"{uuid.uuid4().hex}{ext}",
        mime_type=mime,
        size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        content=content,
    )
