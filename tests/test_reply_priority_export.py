"""Client reply drafts (F5/F7), reopen loop, priorities (F10), CSV export (F11)."""
import csv
import io
import json
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from backend import processing_service as ps
from backend import reply_service as rs
from backend import request_service as svc
from backend.reply_drafter import ReplyFacts, draft_reply, template_draft
from backend.security import PermissionDenied
from database.models import Client, Request, ReplyDraft
from tests.test_pipeline import BAD_EXTRACT, BAD_PDF, CLASSIFY, GOOD_EXTRACT, GOOD_PDF, fake_llm, make, reset_limiter  # noqa: F401
from tests.test_requests import s, users  # noqa: F401


def llm_with_reply(extract, reply):
    base = fake_llm(extract)
    return lambda p, sp: json.dumps(reply) if "emails from an accounting firm" in sp else base(p, sp)


# ---- reply drafter ------------------------------------------------------------------
@pytest.mark.parametrize("lang,needle", [("fr", "Cordialement"), ("en", "Kind regards"), ("ar", "مع أطيب التحيات")])
def test_templates_in_three_languages_list_missing_docs(lang, needle):
    d = template_draft(ReplyFacts(lang, "Cabinet Atlas", missing_documents=["Supplier invoice"]))
    assert needle in d.body and "Supplier invoice" in d.body and "Cabinet Atlas" in d.body


def test_kind_selection():
    assert ReplyFacts("fr", "F", ["x"]).kind == "missing_documents"
    assert ReplyFacts("fr", "F", [], [("a.pdf", "totals")]).kind == "correction_needed"
    assert ReplyFacts("fr", "F").kind == "acknowledgement"


GOOD_REPLY = {"subject": "Document manquant", "body": "Bonjour,\n\nIl nous manque la Supplier invoice pour traiter votre demande. Merci de nous l'envoyer.\n\nCordialement,\nCabinet Atlas"}


def test_valid_ai_draft_is_used():
    d, src = draft_reply(ReplyFacts("fr", "Cabinet Atlas", ["Supplier invoice"]), llm=lambda p, s: json.dumps(GOOD_REPLY))
    assert src == "ai" and d.subject == "Document manquant"


@pytest.mark.parametrize("bad", [
    {**GOOD_REPLY, "body": GOOD_REPLY["body"] + " Votre facture de 99999 TND est approuvée."},   # invented number + approval
    {**GOOD_REPLY, "body": "Bonjour, votre facture a été payée. Supplier invoice reçue, merci beaucoup."},
    {**GOOD_REPLY, "body": "Bonjour, merci pour votre message, nous revenons vers vous très bientôt. Cordialement."},  # omits required doc
    {"subject": "x"}, ])
def test_unsafe_or_invalid_ai_draft_falls_back_to_template(bad):
    d, src = draft_reply(ReplyFacts("fr", "Cabinet Atlas", ["Supplier invoice"]), llm=lambda p, s: json.dumps(bad))
    assert src == "template" and "Supplier invoice" in d.body


def test_ai_failure_or_garbage_falls_back():
    def boom(p, s): raise TimeoutError()
    assert draft_reply(ReplyFacts("en", "F", ["Supplier invoice"]), llm=boom)[1] == "template"
    assert draft_reply(ReplyFacts("en", "F", ["Supplier invoice"]), llm=lambda p, s: "nonsense")[1] == "template"


# ---- service: drafts from real pipeline ---------------------------------------------------
def test_missing_documents_request_gets_draft_not_sent(s):
    acc, r = make(s, [])
    ps.run_pipeline(s, acc, r.id, llm=llm_with_reply(GOOD_EXTRACT, GOOD_REPLY)); s.commit()
    d = rs.latest_draft(s, r.id)
    assert d.kind == "missing_documents" and d.status == "draft" and d.source == "ai"
    assert "reply_drafted" in [e.action for e in svc.recent_audit(s, acc, r.id)]
    assert "reply_sent" not in [e.action for e in svc.recent_audit(s, acc, r.id)]


def test_wrong_total_draft_mentions_problem_but_not_internal_findings(s):
    acc, r = make(s, [("bad.pdf", BAD_PDF)])
    ps.run_pipeline(s, acc, r.id, llm=fake_llm(BAD_EXTRACT)); s.commit()   # reply JSON invalid -> template
    d = rs.latest_draft(s, r.id)
    assert d.kind == "correction_needed" and d.source == "template"
    assert "bad.pdf" in d.body and "totaux" in d.body
    assert "duplicate" not in d.body.lower() and "injection" not in d.body.lower()


def test_verified_invoice_gets_acknowledgement(s):
    acc, r = make(s, [("good.pdf", GOOD_PDF)])
    ps.run_pipeline(s, acc, r.id, llm=fake_llm(GOOD_EXTRACT)); s.commit()
    assert rs.latest_draft(s, r.id).kind == "acknowledgement"


def test_draft_regenerated_only_when_facts_change_and_old_one_kept(s):
    acc, r = make(s, [])
    ps.run_pipeline(s, acc, r.id, llm=fake_llm(GOOD_EXTRACT)); s.commit()
    first = rs.latest_draft(s, r.id)
    assert rs.generate_draft(s, acc, r.id, llm=fake_llm(GOOD_EXTRACT)).id == first.id     # unchanged facts: reuse
    svc.add_documents(s, acc, r.id, [("good.pdf", GOOD_PDF)]); s.commit()
    ps.run_pipeline(s, acc, r.id, llm=fake_llm(GOOD_EXTRACT)); s.commit()
    new = rs.latest_draft(s, r.id)
    assert new.id != first.id and new.kind == "acknowledgement"
    assert s.get(ReplyDraft, first.id).status == "superseded"


def test_f7_loop_documents_arrive_and_request_reopens(s):
    acc, r = make(s, [])
    ps.run_pipeline(s, acc, r.id, llm=fake_llm(GOOD_EXTRACT)); s.commit()
    assert s.get(Request, r.id).status == "requires_correction"
    svc.add_documents(s, acc, r.id, [("good.pdf", GOOD_PDF)]); s.commit()
    assert s.get(Request, r.id).status == "received"
    assert "request_reopened" in [e.action for e in svc.recent_audit(s, acc, r.id)]
    ps.run_pipeline(s, acc, r.id, llm=fake_llm(GOOD_EXTRACT)); s.commit()
    assert s.get(Request, r.id).status == "pending_review" and ps.latest_verification(s, r.id).status == "verified"


def test_edit_draft_audited_validated_and_permissioned(s):
    acc, r = make(s, [])
    ps.run_pipeline(s, acc, r.id, llm=fake_llm(GOOD_EXTRACT)); s.commit()
    row = rs.edit_draft(s, acc, r.id, "Sujet modifié", "Bonjour, texte modifié par le comptable.")
    assert row.source == "edited" and rs.latest_draft(s, r.id).id == row.id
    assert "reply_edited" in [e.action for e in svc.recent_audit(s, acc, r.id)]
    with pytest.raises(ValueError):
        rs.edit_draft(s, acc, r.id, "", "x")
    with pytest.raises(ValueError):
        rs.edit_draft(s, acc, r.id, "ok subject", "x" * 3000)
    _, cli, other = users(s)
    for u in (cli, other):
        with pytest.raises(PermissionDenied):
            rs.edit_draft(s, u, r.id, "abc", "texte assez long ici")
        with pytest.raises(PermissionDenied):
            rs.generate_draft(s, u, r.id)


# ---- priorities ------------------------------------------------------------------------
def test_priority_rules(s):
    acc, r = make(s, [("bad.pdf", BAD_PDF)])
    assert ps.priority_of(s, r)[0] == "medium"                                   # new, unprocessed
    assert ps.priority_of(s, r, now=datetime.utcnow() + timedelta(days=3))[0] == "high"   # stale
    ps.run_pipeline(s, acc, r.id, llm=fake_llm(BAD_EXTRACT)); s.commit()
    assert ps.priority_of(s, r) == ("high", "Verification error")
    acc, g = make(s, [("good.pdf", GOOD_PDF)], subject="ok")
    ps.run_pipeline(s, acc, g.id, llm=fake_llm(GOOD_EXTRACT)); s.commit()
    assert ps.priority_of(s, g)[0] == "low"
    acc, m = make(s, [], subject="none")
    ps.run_pipeline(s, acc, m.id, llm=fake_llm(GOOD_EXTRACT)); s.commit()
    assert ps.priority_of(s, m)[0] == "medium"
    assert ps.priority_of(s, m, now=datetime.utcnow() + timedelta(days=4))[0] == "high"
    order = [x[1] for x in ps.prioritized(s, svc.list_requests(s, acc))]
    assert order == sorted(order, key={"high": 0, "medium": 1, "low": 2}.get)
    g.status = "approved"
    assert ps.priority_of(s, g) == ("low", "Closed")


# ---- CSV export ---------------------------------------------------------------------------
def test_csv_export_content_audit_and_roundtrip(s):
    acc, r = make(s, [("good.pdf", GOOD_PDF)])
    ps.run_pipeline(s, acc, r.id, llm=fake_llm(GOOD_EXTRACT)); s.commit()
    out = ps.export_csv(s, acc)
    rows = list(csv.DictReader(io.StringIO(out)))
    assert len(rows) == 1 and rows[0]["invoice_number"] == "F-2026-0142" and rows[0]["total_ttc"] == "446.250"
    assert rows[0]["verification_status"] == "verified" and rows[0]["unmatched_fields"] == ""
    assert "export_csv" in [e.action for e in ps.list_audit(s, acc)]


def test_csv_formula_injection_neutralised_and_numbers_kept(s):
    assert ps._safe_cell("=HYPERLINK(\"http://evil\")").startswith("'")
    assert ps._safe_cell("+cmd|' /C calc'!A0").startswith("'") and ps._safe_cell("@SUM(1)").startswith("'")
    assert ps._safe_cell("446.250") == "446.250" and ps._safe_cell("-12.5") == "-12.5" and ps._safe_cell(None) == ""


def test_csv_excludes_failed_extractions_and_is_accountant_and_firm_scoped(s):
    acc, r = make(s, [("good.pdf", GOOD_PDF)])
    def down(p, sp):
        if "invoice data extractor" in sp: raise ConnectionError()
        return json.dumps(CLASSIFY)
    ps.run_pipeline(s, acc, r.id, llm=down); s.commit()
    rows = list(csv.DictReader(io.StringIO(ps.export_csv(s, acc))))
    assert len(rows) == 1 and rows[0]["extraction_method"] == "rule_based_fallback"   # exported but clearly marked
    assert rows[0]["verification_status"] == "needs_human_review"
    _, cli, other = users(s)
    with pytest.raises(PermissionDenied):
        ps.export_csv(s, cli)
    with pytest.raises(PermissionDenied):
        ps.export_csv(s, other, [r.id])
    assert len(list(csv.DictReader(io.StringIO(ps.export_csv(s, other))))) == 0
