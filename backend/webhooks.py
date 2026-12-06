"""Outgoing webhooks for workflow tools (Zapier "Catch Hook", Make, n8n...). Fire-and-forget, signed, content-free.

ACORA_WEBHOOK_URL (https) and ACORA_WEBHOOK_SECRET in .env. The payload carries references and statuses only (never document
text or amounts). Header X-ACORA-Signature = hex HMAC-SHA256 of the raw body with the secret. A failure never blocks ACORA.
"""
import hashlib
import hmac
import json
import os
import threading
import urllib.request
from datetime import datetime, timezone

EVENTS = {"request_created": "request.received", "email_imported": "request.imported", "pipeline_completed": "request.ready_for_review",
          "decision_approve": "request.approved", "decision_reject": "request.rejected", "decision_request_correction": "request.sent_back",
          "reply_released": "reply.released"}


def sign(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _post(url: str, body: bytes, secret: str) -> None:
    req = urllib.request.Request(url, data=body, method="POST", headers={"Content-Type": "application/json", "User-Agent": "ACORA-webhook/1",
                                 **({"X-ACORA-Signature": sign(body, secret)} if secret else {})})
    try:
        urllib.request.urlopen(req, timeout=5).close()
    except Exception:  # noqa: BLE001  never block or crash ACORA because a workflow tool is down
        pass


def emit(action: str, request_ref: str | None, status: str | None, client_ref: str | None = None, sync: bool = False) -> bool:
    url = os.getenv("ACORA_WEBHOOK_URL", "").strip()
    event = EVENTS.get(action)
    if not url or event is None:
        return False
    if not url.startswith(("https://", "http://127.0.0.1", "http://localhost")):
        return False                                             # no clear-text webhooks to remote hosts
    body = json.dumps({"event": event, "request": request_ref, "status": status, "client": client_ref,
                       "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}).encode()
    secret = os.getenv("ACORA_WEBHOOK_SECRET", "")
    if sync:
        _post(url, body, secret)
    else:
        threading.Thread(target=_post, args=(url, body, secret), daemon=True).start()
    return True
