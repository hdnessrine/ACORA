"""Outgoing-message connector interface. The MVP only has a SIMULATED connector: it records the
message and never contacts a mail server. A real SMTP/Gmail connector would implement the same
interface; nothing else in ACORA would change."""
import uuid
from dataclasses import dataclass
from typing import Protocol


@dataclass
class SendResult:
    status: str        # "sent_simulated" | "sent"
    external_id: str


class EmailConnector(Protocol):
    def send(self, to: str, subject: str, body: str) -> SendResult: ...


class SimulatedConnector:
    """Does NOT send anything. Result status is explicit so the UI can never claim a real send."""

    def send(self, to: str, subject: str, body: str) -> SendResult:
        return SendResult("sent_simulated", f"sim-{uuid.uuid4().hex[:12]}")


class SMTPConnector:
    """Real delivery over SMTP with VERIFIED TLS (certificate and host name are checked).
    security: "starttls" (port 587), "ssl" (port 465) or "none" (allowed ONLY to localhost, e.g. a test server:
    credentials and messages are never sent in clear text to a remote host). Raises on any failure so ACORA
    never claims a send that failed. Credentials come from the environment (.env, never committed)."""

    LOCAL = ("localhost", "127.0.0.1", "::1")

    def __init__(self, host: str, port: int, sender: str, user: str = "", password: str = "",
                 starttls: bool | None = None, timeout: float = 20, security: str | None = None, tls_context=None):
        if security is None:
            security = "starttls" if starttls in (None, True) else "none"
        if security not in ("starttls", "ssl", "none"):
            raise ValueError("security must be starttls, ssl or none")
        if security == "none" and host not in self.LOCAL:
            raise ValueError("Plain (unencrypted) SMTP is only allowed to localhost: use starttls or ssl.")
        self.host, self.port, self.sender = host, port, sender
        self.user, self.password, self.timeout, self.security = user, password, timeout, security
        self.tls_context = tls_context     # default: ssl.create_default_context() = verifies certificate + host name

    def send(self, to: str, subject: str, body: str) -> SendResult:
        import smtplib
        import ssl
        from email.message import EmailMessage
        from email.utils import make_msgid
        for value in (to, subject, self.sender):  # header-injection guard
            if any(ch in value for ch in (chr(13), chr(10))):
                raise ValueError("Line breaks are not allowed in email headers.")
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.sender, to, subject
        msg["Message-ID"] = make_msgid(domain="acora.local")
        msg.set_content(body, charset="utf-8")
        ctx = self.tls_context or ssl.create_default_context()
        if self.security == "ssl":
            smtp = smtplib.SMTP_SSL(self.host, self.port, timeout=self.timeout, context=ctx)
        else:
            smtp = smtplib.SMTP(self.host, self.port, timeout=self.timeout)
        with smtp:
            if self.security == "starttls":
                smtp.starttls(context=ctx)
            if self.user:
                smtp.login(self.user, self.password)
            refused = smtp.send_message(msg)
        if refused:
            raise RuntimeError(f"Server refused recipient(s): {list(refused)}")
        return SendResult("sent", msg["Message-ID"])


def get_connector() -> "EmailConnector":
    """SMTP if configured in the environment, otherwise the simulated connector."""
    import os
    host = os.getenv("ACORA_SMTP_HOST", "").strip()
    if not host or (not (os.getenv("ACORA_SMTP_USER", "").strip() and os.getenv("ACORA_SMTP_PASSWORD", "").strip()) and host not in SMTPConnector.LOCAL):
        return SimulatedConnector()          # no host, or a remote host without a login and password yet (still being set up): nothing is really sent
    return SMTPConnector(host, int(os.getenv("ACORA_SMTP_PORT", "587")), os.getenv("ACORA_SMTP_FROM", "acora@localhost"),
                         os.getenv("ACORA_SMTP_USER", ""), os.getenv("ACORA_SMTP_PASSWORD", ""),
                         os.getenv("ACORA_SMTP_STARTTLS", "true").lower() == "true")
