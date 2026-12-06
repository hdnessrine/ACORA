"""Test isolation: a fixed encryption key so tests never touch (or create) storage/.acora.key."""
import os

from cryptography.fernet import Fernet

os.environ.setdefault("ACORA_ENCRYPTION_KEY", Fernet.generate_key().decode())

# Safety: a test must never touch the developer's real database (rows would be encrypted with a throw-away key and become unreadable).
import tempfile  # noqa: E402
os.environ.setdefault("ACORA_DB_PATH", os.path.join(tempfile.mkdtemp(prefix="acora_test_"), "t.db"))

# Safety: tests must never read the developer's .env mailbox settings (they would send real e-mail or read the real mailbox).
for _k in ("ACORA_SMTP_HOST", "ACORA_SMTP_USER", "ACORA_SMTP_PASSWORD", "ACORA_SMTP_FROM", "ACORA_IMAP_HOST", "ACORA_IMAP_USER",
           "ACORA_IMAP_PASSWORD", "ACORA_ACCOUNTANT_EMAIL"):
    os.environ[_k] = ""
os.environ["ACORA_AUTO_IMPORT"] = "false"
