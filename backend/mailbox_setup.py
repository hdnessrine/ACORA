"""One-screen mailbox connection for non-technical users: test the login, save it, start the watcher.
The address and app password are written to the local, git-ignored .env file (never to the database, never logged, never shown again)."""
import imaplib
import os
import smtplib
import ssl
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.security import require_accountant
from database.models import AuditEvent, User

PROVIDERS = {   # name -> (imap host, smtp host, where to create the app password)
    "Gmail": ("imap.gmail.com", "smtp.gmail.com", "https://myaccount.google.com/apppasswords"),
    "Outlook / Hotmail": ("outlook.office365.com", "smtp.office365.com", "https://account.live.com/proofs/AppPassword"),
    "Yahoo": ("imap.mail.yahoo.com", "smtp.mail.yahoo.com", "https://login.yahoo.com/account/security/app-passwords"),
}
TWO_STEP_LINK = {"Gmail": "https://myaccount.google.com/signinoptions/twosv",
                 "Outlook / Hotmail": "https://account.microsoft.com/security",
                 "Yahoo": "https://login.yahoo.com/account/security"}
ENV_PATH = Path(__file__).resolve().parent.parent / ".env"


class SetupError(Exception):
    """Message is written for a non-technical person."""


def _clean(address: str, password: str) -> tuple[str, str]:
    address, password = (address or "").strip().lower(), (password or "").replace(" ", "").strip()
    if "@" not in address or " " in address or any(c in address + password for c in "\r\n"):
        raise SetupError("Please type your full e-mail address, for example name@gmail.com.")
    if len(password) < 8:
        raise SetupError("Please paste the 16-letter app password you created (the spaces do not matter).")
    return address, password


def test_connection(provider: str, address: str, password: str) -> None:
    """Raises SetupError with a plain-language reason if the mailbox cannot be opened or e-mails cannot be sent."""
    address, password = _clean(address, password)
    imap_host, smtp_host, _ = PROVIDERS[provider]
    try:
        box = imaplib.IMAP4_SSL(imap_host, 993, timeout=20)
        try:
            box.login(address, password)
        finally:
            try:
                box.logout()
            except Exception:  # noqa: BLE001
                pass
    except imaplib.IMAP4.error:
        raise SetupError(f"{provider} refused this password. Use the 16-letter APP password from step 2, not your normal password. "
                         "Also check that step 1 (2-step verification) is on and that IMAP is enabled in the mail settings.") from None
    except OSError:
        raise SetupError("ACORA could not reach the mail server. Check your internet connection and try again.") from None
    try:
        with smtplib.SMTP(smtp_host, 587, timeout=20) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(address, password)
    except smtplib.SMTPAuthenticationError:
        raise SetupError("Reading mail works, but sending was refused. Create a new app password and try again.") from None
    except (OSError, smtplib.SMTPException):
        raise SetupError("Reading mail works, but ACORA could not reach the sending server. Try again in a minute.") from None


def _write_env(values: dict[str, str], path: Path = ENV_PATH) -> None:
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    done = set()
    for i, line in enumerate(lines):
        key = line.split("=", 1)[0].strip()
        if key in values and not line.lstrip().startswith("#"):
            lines[i] = f"{key}={values[key]}"
            done.add(key)
    lines += [f"{k}={v}" for k, v in values.items() if k not in done]
    tmp = path.with_suffix(".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    tmp.replace(path)


def connect(s: Session, user: User, provider: str, address: str, password: str, env_path: Path = ENV_PATH, check: bool = True) -> None:
    """Tests, saves and starts watching. The caller commits."""
    require_accountant(user)
    address, password = _clean(address, password)
    if check:
        test_connection(provider, address, password)
    imap_host, smtp_host, _ = PROVIDERS[provider]
    values = {"ACORA_IMAP_HOST": imap_host, "ACORA_IMAP_PORT": "993", "ACORA_IMAP_USER": address, "ACORA_IMAP_PASSWORD": password,
              "ACORA_ACCOUNTANT_EMAIL": address, "ACORA_AUTO_IMPORT": "true", "ACORA_POLL_SECONDS": os.getenv("ACORA_POLL_SECONDS", "60"),
              "ACORA_SMTP_HOST": smtp_host, "ACORA_SMTP_PORT": "587", "ACORA_SMTP_SECURITY": "starttls",
              "ACORA_SMTP_USER": address, "ACORA_SMTP_PASSWORD": password, "ACORA_SMTP_FROM": address}
    _write_env(values, env_path)
    os.environ.update(values)                       # active at once, no restart
    if not s.scalars(select(User).where(User.email == address)).first():
        user.email = address                        # the account is opened with the same mailbox
    s.add(AuditEvent(firm_id=user.firm_id, request_id=None, actor=user.name, action="mailbox_connected", detail=f"{provider} mailbox connected (no secret logged)"))
    s.flush()
    from backend import auto_import
    auto_import.start()


def is_connected() -> bool:
    return bool(os.getenv("ACORA_IMAP_HOST", "").strip() and os.getenv("ACORA_IMAP_USER", "").strip() and os.getenv("ACORA_IMAP_PASSWORD", "").strip())


def connected_address() -> str:
    return os.getenv("ACORA_IMAP_USER", "")
