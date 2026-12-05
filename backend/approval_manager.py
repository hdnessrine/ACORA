"""Human approval workflow. ACORA only prepares; an accountant decides. Everything here is
enforced in the backend (not just hidden buttons) and every decision is an immutable, audited record.

Rules
- Only an accountant of the same firm can decide (require_accountant + firm scoping).
- A decision needs a CURRENT verification (not older than the latest document) and an explicit
  "I reviewed the documents and extracted data" confirmation.
- Approving a request whose verification is not 'verified' needs an explicit override + a written reason.
- Rejecting / requesting correction needs a written reason.
- A request can be decided once: the status change is a conditional UPDATE (race-safe); reopening is audited.
- A reply is released only if the accountant approves EXACTLY the text shown (hash check), once per draft.
"""
import hashlib
import re
from dataclasses import dataclass, field

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend import processing_service as ps
from backend import request_service as svc
from backend.email_connector import EmailConnector, get_connector
from backend.security import require_accountant
from database.models import ApprovalRecord, OutboxMessage, ReplyDraft, Request, RequestComment, User

MIN_REASON = 10
MAX_COMMENT = 2000
_EMAIL = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")
DECISIONS = {"approve": "approved", "reject": "rejected", "request_correction": "requires_correction"}


class ApprovalError(Exception):
    """A rule of the approval workflow was not satisfied. The message is safe to show the user."""


@dataclass
class DecisionState:
    can_decide: bool
    blockers: list[str] = field(default_factory=list)
    verification_status: str | None = None
    needs_override: bool = False
    errors: int = 0
    warnings: int = 0
    closed: bool = False  # already approved/rejected


def _verification_state(s: Session, req: Request):
    v = ps.latest_verification(s, req.id)
    if v is None:
        return None, "Run ACORA processing first: there is no verification for this request."
    newest_doc = max((d.uploaded_at for d in req.documents), default=None)
    if newest_doc is not None and newest_doc > v.created_at:
        return v, "Documents were added after the last verification: run processing again."
    return v, None


def decision_state(s: Session, user: User, request_id: int) -> DecisionState:
    require_accountant(user)
    req = svc.get_request(s, user, request_id)
    if req.status in ("approved", "rejected"):
        return DecisionState(False, [f"This request is already {req.status}. Reopen it to change the decision."], closed=True)
    v, problem = _verification_state(s, req)
    st = DecisionState(True, verification_status=v.status if v else None)
    if v is not None:
        import json
        checks = json.loads(v.checks_json)
        st.errors = sum(c["severity"] == "error" for c in checks)
        st.warnings = sum(c["severity"] == "warning" for c in checks)
        st.needs_override = v.status != "verified"
    if problem:
        st.can_decide, st.blockers = False, [problem]
    elif req.status != "pending_review":
        st.can_decide = False
        st.blockers = [f"Request is '{req.status}', not ready for a decision (it must be pending review)."]
    return st


def _record(s, user, req, kind, decision, comment, v=None, override=False, draft_id=None) -> ApprovalRecord:
    row = ApprovalRecord(request_id=req.id, kind=kind, decision=decision, comment=comment, decided_by_id=user.id,
                         decided_by_name=user.name, verification_id=v.id if v else None,
                         verification_status=v.status if v else "", override=override, draft_id=draft_id)
    s.add(row)
    return row


def _transition(s: Session, req: Request, allowed_from: tuple[str, ...], new_status: str) -> None:
    """Conditional UPDATE: succeeds only if nobody changed the status in the meantime."""
    res = s.execute(update(Request).where(Request.id == req.id, Request.status.in_(allowed_from))
                    .values(status=new_status))
    if res.rowcount != 1:
        raise ApprovalError("This request was just decided or changed by someone else. Refresh and review again.")
    s.refresh(req)


def decide(s: Session, user: User, request_id: int, decision: str, comment: str, reviewed: bool,
           override: bool = False) -> ApprovalRecord:
    require_accountant(user)
    if decision not in DECISIONS:
        raise ApprovalError("Unknown decision.")
    req = svc.get_request(s, user, request_id)
    if not reviewed:
        raise ApprovalError("Confirm that you reviewed the documents and extracted data before deciding.")
    comment = (comment or "").strip()
    if len(comment) > MAX_COMMENT:
        raise ApprovalError("Comment is too long.")
    state = decision_state(s, user, request_id)
    if not state.can_decide:
        raise ApprovalError(state.blockers[0])
    v = ps.latest_verification(s, req.id)
    use_override = False
    if decision == "approve":
        if state.needs_override:
            if not override:
                raise ApprovalError(f"Verification is '{state.verification_status}' ({state.errors} error(s), "
                                    f"{state.warnings} warning(s)). To approve anyway, tick the override box and explain why.")
            if len(comment) < MIN_REASON:
                raise ApprovalError(f"Explain in at least {MIN_REASON} characters why you approve despite the issues.")
            use_override = True
    elif len(comment) < MIN_REASON:
        raise ApprovalError(f"A reason of at least {MIN_REASON} characters is required.")

    _transition(s, req, ("pending_review",), DECISIONS[decision])
    row = _record(s, user, req, "request_decision", decision, comment, v, use_override)
    svc._audit(s, user, f"decision_{decision}", f"{decision} by accountant; verification={v.status}; "
               f"comment={len(comment)} chars", req)
    if use_override:
        svc._audit(s, user, "approval_override", f"approved despite verification={v.status}", req)
    s.flush()
    return row


def reopen(s: Session, user: User, request_id: int, comment: str) -> ApprovalRecord:
    require_accountant(user)
    req = svc.get_request(s, user, request_id)
    comment = (comment or "").strip()
    if len(comment) < MIN_REASON:
        raise ApprovalError(f"A reason of at least {MIN_REASON} characters is required to reopen.")
    if len(comment) > MAX_COMMENT:
        raise ApprovalError("Comment is too long.")
    if req.status not in ("approved", "rejected"):
        raise ApprovalError("Only an approved or rejected request can be reopened.")
    prev = req.status
    _transition(s, req, ("approved", "rejected"), "pending_review")
    row = _record(s, user, req, "reopen", "reopen", comment, ps.latest_verification(s, req.id))
    svc._audit(s, user, "decision_reopened", f"reopened from {prev}; comment={len(comment)} chars", req)
    s.flush()
    return row


def add_comment(s: Session, user: User, request_id: int, text: str) -> RequestComment:
    require_accountant(user)
    req = svc.get_request(s, user, request_id)
    text = (text or "").strip()
    if not text:
        raise ApprovalError("A comment cannot be empty.")
    if len(text) > MAX_COMMENT:
        raise ApprovalError(f"A comment is limited to {MAX_COMMENT} characters.")
    row = RequestComment(request_id=req.id, author_id=user.id, author_name=user.name, text=text)
    s.add(row)
    svc._audit(s, user, "comment_added", f"{len(text)} chars", req)  # text itself is not copied into the log
    s.flush()
    return row


def list_comments(s: Session, user: User, request_id: int) -> list[RequestComment]:
    require_accountant(user)
    req = svc.get_request(s, user, request_id)
    return list(s.scalars(select(RequestComment).where(RequestComment.request_id == req.id).order_by(RequestComment.id)))


def history(s: Session, user: User, request_id: int) -> list[ApprovalRecord]:
    require_accountant(user)
    req = svc.get_request(s, user, request_id)
    return list(s.scalars(select(ApprovalRecord).where(ApprovalRecord.request_id == req.id).order_by(ApprovalRecord.id.desc())))


def draft_fingerprint(subject: str, body: str) -> str:
    return hashlib.sha256(f"{subject}\n\x00\n{body}".encode()).hexdigest()


def approve_and_send_reply(s: Session, user: User, request_id: int, draft_id: int, fingerprint: str,
                           reviewed: bool, connector: EmailConnector | None = None) -> OutboxMessage:
    """Release the reply to the client. The accountant approves the exact text they saw (fingerprint)."""
    require_accountant(user)
    req = svc.get_request(s, user, request_id)
    if not reviewed:
        raise ApprovalError("Confirm that you read the message before sending it.")
    draft = s.get(ReplyDraft, draft_id)
    if draft is None or draft.request_id != req.id:
        raise ApprovalError("Draft not found for this request.")
    if draft.status != "draft":
        raise ApprovalError("This draft was already sent or replaced. Reload the page to see the current draft.")
    if draft_fingerprint(draft.subject, draft.body) != fingerprint:
        raise ApprovalError("The draft changed after you opened it. Read the current text and approve again.")
    to = (req.sender or "").strip()
    if not _EMAIL.match(to):
        raise ApprovalError("This request has no valid client email address, so nothing can be sent.")
    res = s.execute(update(ReplyDraft).where(ReplyDraft.id == draft.id, ReplyDraft.status == "draft").values(status="sent"))
    if res.rowcount != 1:
        raise ApprovalError("This draft was just sent by someone else.")
    result = (connector or get_connector()).send(to, draft.subject, draft.body)  # raises -> caller rolls back
    msg = OutboxMessage(request_id=req.id, draft_id=draft.id, to_address=to, subject=draft.subject, body=draft.body,
                        status=result.status, external_id=result.external_id, approved_by_id=user.id)
    s.add(msg)
    _record(s, user, req, "reply_send", "send", "", ps.latest_verification(s, req.id), draft_id=draft.id)
    svc._audit(s, user, "reply_released", f"{result.status} to @{to.split('@')[-1]} (draft {draft.id})", req)
    s.flush()
    return msg


def list_outbox(s: Session, user: User, request_id: int) -> list[OutboxMessage]:
    require_accountant(user)
    req = svc.get_request(s, user, request_id)
    return list(s.scalars(select(OutboxMessage).where(OutboxMessage.request_id == req.id).order_by(OutboxMessage.id.desc())))
