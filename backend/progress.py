"""Where is this request in the agent pipeline? Derived only from stored data (no new state).

Steps: Received -> Understood -> Read -> Extracted -> Verified -> Decision.
States: done | current | attention (done but needs a human look) | todo | skipped (nothing to do, e.g. no documents).
"""
import json
from dataclasses import dataclass

from sqlalchemy.orm import Session

from backend import analysis_service as an
from backend import processing_service as ps
from database.models import Request


@dataclass
class Step:
    key: str
    label: str
    state: str
    detail: str = ""


def request_progress(s: Session, req: Request) -> list[Step]:
    steps: list[Step] = [Step("received", "Received", "done", f"{len(req.documents)} document(s)")]

    a = an.latest_analysis(s, req.id)
    if a is None:
        steps.append(Step("understood", "Understood", "todo"))
    elif a.outcome == "ok":
        steps.append(Step("understood", "Understood", "attention" if a.needs_human_review else "done", a.request_type.replace("_", " ")))
    else:
        steps.append(Step("understood", "Understood", "attention", "AI unavailable: keyword guess"))

    if not req.documents:
        steps += [Step("read", "Read", "skipped", "no documents"), Step("extracted", "Extracted", "skipped", "no documents")]
    else:
        reads = [an.latest_read(s, d.id) for d in req.documents]
        if any(r is None for r in reads):
            steps.append(Step("read", "Read", "todo"))
        elif any(r.status != "ok" for r in reads):
            steps.append(Step("read", "Read", "attention", "some pages need a human"))
        else:
            steps.append(Step("read", "Read", "done", ", ".join(sorted({r.method for r in reads if r.method}))))
        exts = [ps.latest_extraction(s, d.id) for d in req.documents]
        if any(e is None for e in exts):
            steps.append(Step("extracted", "Extracted", "todo"))
        elif any(e.outcome != "ok" for e in exts):
            steps.append(Step("extracted", "Extracted", "attention", "extraction failed"))
        elif any('"rule_based_fallback"' in e.data_json for e in exts if e.outcome == "ok"):
            steps.append(Step("extracted", "Extracted", "attention", "rule-based fallback"))
        else:
            steps.append(Step("extracted", "Extracted", "done"))

    v = ps.latest_verification(s, req.id)
    if v is None:
        steps.append(Step("verified", "Verified", "todo"))
    else:
        errors = sum(c["severity"] == "error" for c in json.loads(v.checks_json))
        steps.append(Step("verified", "Verified", "done" if v.status == "verified" else "attention",
                          v.status.replace("_", " ") + (f" · {errors} error(s)" if errors else "")))

    decision = {"approved": ("done", "Approved"), "rejected": ("done", "Rejected"),
                "requires_correction": ("attention", "Waiting for documents / correction"),
                "pending_review": ("todo", "Your decision")}.get(req.status, ("todo", ""))
    steps.append(Step("decision", "Decision", decision[0], decision[1]))

    for st in steps:                       # the first unfinished step is "current"
        if st.state == "todo":
            st.state = "current"
            break
    return steps
