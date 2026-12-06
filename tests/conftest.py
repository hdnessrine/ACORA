"""Test isolation: a fixed encryption key so tests never touch (or create) storage/.acora.key."""
import os

from cryptography.fernet import Fernet

os.environ.setdefault("ACORA_ENCRYPTION_KEY", Fernet.generate_key().decode())

# Safety: a test must never touch the developer's real database (rows would be encrypted with a throw-away key and become unreadable).
import tempfile  # noqa: E402
os.environ.setdefault("ACORA_DB_PATH", os.path.join(tempfile.mkdtemp(prefix="acora_test_"), "t.db"))
