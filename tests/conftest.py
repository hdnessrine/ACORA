"""Test isolation: a fixed encryption key so tests never touch (or create) storage/.acora.key."""
import os

from cryptography.fernet import Fernet

os.environ.setdefault("ACORA_ENCRYPTION_KEY", Fernet.generate_key().decode())
