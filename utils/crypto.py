"""Encryption at rest (Fernet = AES-128-CBC + HMAC-SHA256, authenticated).

Key: ACORA_ENCRYPTION_KEY (a Fernet key) from the environment / .env. If it is absent a key is generated once and stored in
storage/.acora.key (git-ignored) so a local install works out of the box. IN PRODUCTION set the variable and keep the key
OUT of the repository and OUT of the backups: a backup without the key is unreadable, by design.

What is encrypted: every stored upload (files on disk) and the sensitive text columns (client message, page text, extracted
data, reply drafts, outbox messages, comments, field corrections). Legacy plaintext rows/files stay readable (pass-through).
What is NOT encrypted: request reference, subject, status, timestamps, names of clients (needed to list and search).
"""
import os
from functools import lru_cache
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from config import BASE_DIR

PREFIX = "enc:v1:"
KEY_FILE = BASE_DIR / "storage" / ".acora.key"


@lru_cache(maxsize=1)
def _fernet() -> Fernet:
    key = os.getenv("ACORA_ENCRYPTION_KEY", "").strip()
    if not key:
        if KEY_FILE.exists():
            key = KEY_FILE.read_text().strip()
        else:
            key = Fernet.generate_key().decode()
            KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
            KEY_FILE.write_text(key)
            try:
                os.chmod(KEY_FILE, 0o600)
            except OSError:
                pass
    return Fernet(key.encode())


def reset_key_cache() -> None:
    _fernet.cache_clear()


def encrypt_bytes(data: bytes) -> bytes:
    return _fernet().encrypt(data)


def decrypt_bytes(blob: bytes) -> bytes:
    """Legacy plaintext (not a Fernet token) is returned unchanged."""
    if not blob.startswith(b"gAAAA"):
        return blob
    try:
        return _fernet().decrypt(blob)
    except InvalidToken as e:
        raise ValueError("Stored data cannot be decrypted: wrong or missing ACORA_ENCRYPTION_KEY.") from e


def encrypt_text(text: str | None) -> str | None:
    if text is None or text == "":
        return text
    return PREFIX + _fernet().encrypt(text.encode("utf-8")).decode("ascii")


def decrypt_text(value: str | None) -> str | None:
    if value is None or not value.startswith(PREFIX):
        return value                     # legacy plaintext
    try:
        return _fernet().decrypt(value[len(PREFIX):].encode("ascii")).decode("utf-8")
    except InvalidToken as e:
        raise ValueError("Stored data cannot be decrypted: wrong or missing ACORA_ENCRYPTION_KEY.") from e
