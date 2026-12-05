"""Backend access control (Hour 2 subset: firm/client scoping). Extended in Hour 7."""
from database.models import Request, User


class PermissionDenied(PermissionError):
    pass


def can_access_request(user: User, request: Request) -> bool:
    if request.firm_id != user.firm_id:
        return False
    if user.role == "client":
        return user.client_id == request.client_id
    return user.role == "accountant"


def require_request_access(user: User, request: Request) -> None:
    if not can_access_request(user, request):
        raise PermissionDenied("You are not authorized to access this request.")


import re

_INJECTION_PATTERNS = [
    r"ignore (all |any )?(previous|prior|above) (instructions|rules)",
    r"disregard (the |all )?(previous|system) ",
    r"you are now ", r"system prompt", r"approve (this|the) (invoice|request)",
    r"mark (this|it) as (verified|approved)",
    r"ignore[rz]? (les |toutes les )?(instructions|consignes) (précédentes|ci-dessus)",
    r"تجاهل (جميع )?التعليمات", r"وافق على هذه الفاتورة",
]
_INJECTION_RE = re.compile("|".join(_INJECTION_PATTERNS), re.IGNORECASE)


def detect_prompt_injection(text: str) -> bool:
    """Heuristic flag only. The real defence is: no tools, fixed schema, human review."""
    return bool(_INJECTION_RE.search(text or ""))


# ---- Hour 7 additions ------------------------------------------------------------------
import time
from collections import defaultdict, deque


def require_accountant(user: User) -> None:
    """Sensitive operations (processing, approvals, audit log) are accountant-only, enforced here."""
    if user.role != "accountant":
        raise PermissionDenied("Only an accountant can perform this action.")


class RateLimited(Exception):
    pass


class RateLimiter:
    """Sliding-window limiter (in-memory, per user): protects the AI backend from runaway use."""

    def __init__(self, max_calls: int, window_seconds: float, clock=time.monotonic):
        self.max_calls, self.window, self.clock = max_calls, window_seconds, clock
        self._calls: dict[int, deque] = defaultdict(deque)
        self._lock = __import__("threading").Lock()

    def check(self, user_id: int) -> None:
        with self._lock:     # parallel workers call this concurrently
            now, q = self.clock(), self._calls[user_id]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.max_calls:
                raise RateLimited(f"Too many processing runs: limit is {self.max_calls} per "
                                  f"{int(self.window // 60)} minutes. Try again shortly.")
            q.append(now)


pipeline_limiter = RateLimiter(max_calls=40, window_seconds=600)
