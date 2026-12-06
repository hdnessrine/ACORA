"""Background watcher: the app keeps waiting for new e-mails. Every ACORA_POLL_SECONDS (default 60) it reads the unread
mails of the configured mailbox (IMAP), imports those with documents, and runs the full ACORA processing on them, with no
click needed. Approving, rejecting and sending anything to a client still needs the accountant (human in the loop).
Also imports .eml files from the drop folder. Disable with ACORA_AUTO_IMPORT=false."""
import os
import threading
import time
from datetime import datetime

from sqlalchemy import select

from backend import mail_intake, processing_service as ps
from database.database import session_scope
from database.models import User

STATUS = {"running": False, "last_run": None, "last_result": "not run yet", "error": "", "runs": 0}
_LOCK = threading.Lock()
_STARTED = False


def enabled() -> bool:
    return os.getenv("ACORA_AUTO_IMPORT", "true").lower() == "true" and (mail_intake.imap_from_env() is not None or bool(mail_intake.pending_in_drop_folder()))


def _actor(s) -> User | None:
    mailbox = (os.getenv("ACORA_ACCOUNTANT_EMAIL") or os.getenv("ACORA_IMAP_USER") or "").strip().lower()
    q = select(User).where(User.role == "accountant").order_by(User.id)
    users = list(s.scalars(q))
    return next((u for u in users if mailbox and u.email == mailbox), users[0] if users else None)


def run_once(llm=None, connector=None) -> dict:
    """One cycle: fetch + import + process. Safe to call from tests (pass connector/llm)."""
    with _LOCK:
        STATUS["running"] = True
        try:
            result = {"imported": 0, "processed": 0, "failed": 0}
            with session_scope() as s:
                actor = _actor(s)
                if actor is None:
                    return result
                connector = connector or mail_intake.imap_from_env()
                if connector is not None:
                    r = mail_intake.fetch_and_import(s, actor, connector)
                    result["imported"] += r["imported"]
                d = mail_intake.import_drop_folder(s, actor) if mail_intake.pending_in_drop_folder() else {"imported": 0}
                result["imported"] += d["imported"]
                aid = actor.id
            with session_scope() as s:
                done, failed, err = ps.process_all_unprocessed(s, s.get(User, aid), llm=llm)
                result["processed"], result["failed"] = done, failed
                STATUS["error"] = err or ""
            STATUS["last_result"] = f"{result['imported']} new e-mail(s) imported, {result['processed']} processed"
            return result
        except Exception as e:  # noqa: BLE001  the watcher must never die
            STATUS["error"] = f"{e.__class__.__name__}: {str(e)[:160]}"
            STATUS["last_result"] = "failed"
            return {"imported": 0, "processed": 0, "failed": 0}
        finally:
            STATUS["running"] = False
            STATUS["last_run"] = datetime.now()
            STATUS["runs"] += 1


def _loop(interval: int) -> None:
    while True:
        run_once()
        time.sleep(interval)


def start() -> bool:
    """Starts the watcher thread once per process. Returns True if it is running."""
    global _STARTED
    if _STARTED:
        return True
    if not enabled():
        return False
    _STARTED = True
    threading.Thread(target=_loop, args=(max(15, int(float(os.getenv("ACORA_POLL_SECONDS", "60")))),), daemon=True, name="acora-mail-watcher").start()
    return True
