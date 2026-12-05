"""Builds reply facts from stored analysis + verification, creates/edits drafts. Drafts only: no sending."""
import json
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend import analysis_service as an
from backend import processing_service as ps
from backend import request_service as svc
from backend.ai_engine import ask_claude
from backend.reply_drafter import CLIENT_FACING, ReplyFacts, draft_reply
from backend.security import require_accountant
from database.models import ReplyDraft, User

MAX_BODY = 2500


def build_facts(s: Session, user: User, request_id: int) -> ReplyFacts:
    req = svc.get_request(s, user, request_id)
    a = an.latest_analysis(s, req.id)
    lang = a.language if a and a.outcome == "ok" and a.language in ("fr", "ar", "en") else "fr"
    missing = json.loads(a.missing_documents) if a and a.outcome == "ok" and not req.documents else []
    v = ps.latest_verification(s, req.id)
    issues: list[tuple[str, str]] = []
    if v is not None:
        for c in json.loads(v.checks_json):
            key = CLIENT_FACING.get(c["code"])
            if key and c["severity"] in ("error", "warning") and c.get("document"):
                if (c["document"], key) not in issues:
                    issues.append((c["document"], key))
    return ReplyFacts(language=lang, firm_name=req.firm_name, missing_documents=missing, issues=issues)


def latest_draft(s: Session, request_id: int) -> ReplyDraft | None:
    return s.scalars(select(ReplyDraft).where(ReplyDraft.request_id == request_id, ReplyDraft.status == "draft")
                     .order_by(ReplyDraft.id.desc())).first()


def generate_draft(s: Session, user: User, request_id: int, llm: Callable[[str, str], str] | None = None,
                   force: bool = False) -> ReplyDraft:
    """Create a draft unless an up-to-date one exists (same facts). Older drafts are superseded, not deleted."""
    require_accountant(user)
    req = svc.get_request(s, user, request_id)
    facts = build_facts(s, user, req.id)
    digest = facts.digest()
    cur = latest_draft(s, req.id)
    if cur is not None and cur.facts_hash == digest and not force:
        return cur
    if cur is None and not force:  # an identical reply was already released: do not draft it again
        last = s.scalars(select(ReplyDraft).where(ReplyDraft.request_id == req.id, ReplyDraft.status == "sent")
                         .order_by(ReplyDraft.id.desc())).first()
        if last is not None and last.facts_hash == digest:
            return last
    if cur is not None:
        cur.status = "superseded"
    draft, source = draft_reply(facts, llm=llm)
    row = ReplyDraft(request_id=req.id, kind=facts.kind, language=facts.language, subject=draft.subject,
                     body=draft.body, source=source, facts_hash=digest)
    s.add(row)
    svc._audit(s, user, "reply_drafted", f"kind={facts.kind} lang={facts.language} source={source}", req)
    s.flush()
    return row


def edit_draft(s: Session, user: User, request_id: int, subject: str, body: str) -> ReplyDraft:
    """Accountant edits the wording. Recorded as a change to important information."""
    require_accountant(user)
    req = svc.get_request(s, user, request_id)
    cur = latest_draft(s, req.id)
    if cur is None:
        raise LookupError("There is no draft to edit.")
    subject, body = subject.strip(), body.strip()
    if len(subject) < 3 or len(body) < 10:
        raise ValueError("Subject and message cannot be empty.")
    if len(body) > MAX_BODY or len(subject) > 200:
        raise ValueError("Message is too long.")
    cur.status = "superseded"
    row = ReplyDraft(request_id=req.id, kind=cur.kind, language=cur.language, subject=subject, body=body,
                     source="edited", facts_hash=cur.facts_hash)
    s.add(row)
    svc._audit(s, user, "reply_edited", f"draft {cur.id} edited by accountant", req)
    s.flush()
    return row
