"""'ACORA suggests': a rule-based, explained recommendation for the accountant. Advisory only: the decision is always human."""
import json
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from backend import analysis_service as an
from backend import processing_service as ps
from database.models import Request


@dataclass
class Recommendation:
    kind: str                   # approve | review | send_back | request_documents | process | closed
    title: str
    reasons: list[str] = field(default_factory=list)
    tone: str = "info"          # ok | warn | err | rev | info


def recommend(s: Session, req: Request) -> Recommendation:
    if req.status in ("approved", "rejected"):
        return Recommendation("closed", f"This request is {req.status}.", ["Reopen it from the Accountant approval tab if something changed."], "info")
    if not req.documents:
        a = an.latest_analysis(s, req.id)
        miss = json.loads(a.missing_documents) if a and a.missing_documents else []
        return Recommendation("request_documents", "Ask the client for the missing document(s)",
                              [f"No attachment received" + (f"; needed: {', '.join(miss)}" if miss else ""),
                               "A reply is drafted in the Client reply tab: read it, then release it."], "warn")
    v = ps.latest_verification(s, req.id)
    if v is None:
        return Recommendation("process", "Run the ACORA processing first", ["Nothing has been read, extracted or verified yet."], "info")
    checks = json.loads(v.checks_json)
    bad = [c["message"] for c in checks if c["severity"] == "error"][:3]
    warn = [c["message"] for c in checks if c["severity"] == "warning"][:3]
    dups = json.loads(v.duplicates_json)
    if dups:
        warn.insert(0, "Possible duplicate of an earlier document: check the Possible duplicates list.")
    if v.status == "error":
        return Recommendation("send_back", "Send back for correction", bad + ["A corrected document or a corrected value is needed before approval."], "err")
    if v.status == "needs_human_review":
        return Recommendation("review", "Check the original document yourself", (warn or ["Extraction was unreliable or uncertain."])[:3]
                              + ["Use “Correct a value” if the extracted figure is wrong."], "rev")
    if v.status == "warning":
        return Recommendation("review", "Review the warnings, then decide", warn[:3] or ["Something needs your attention."], "warn")
    return Recommendation("approve", "Ready to approve", ["All automated checks passed (arithmetic, VAT, dates, duplicates).",
                                                         "This is a suggestion: approving is your decision."], "ok")
