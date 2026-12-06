"""Accountant corrections: modifications are recorded (who, when, why, before, after), re-verified, permissioned and audited."""
import pytest
from sqlalchemy import select

from backend import approval_manager as am
from backend import processing_service as ps
from backend import request_service as svc
from backend.security import PermissionDenied
from database.models import Document, FieldCorrection
from tests.test_pipeline import BAD_EXTRACT, BAD_PDF, GOOD_EXTRACT, GOOD_PDF, fake_llm, make
from tests.test_requests import s, users  # noqa: F401


def bad_request(s):
    acc, r = make(s, [("bad.pdf", BAD_PDF)])
    ps.run_pipeline(s, acc, r.id, llm=fake_llm(BAD_EXTRACT)); s.commit()
    doc = s.scalars(select(Document)).one()
    return acc, r, doc


def test_correction_fixes_the_figures_is_reverified_and_recorded(s):
    acc, r, doc = bad_request(s)
    assert ps.latest_verification(s, r.id).status == "error"
    c = ps.correct_field(s, acc, r.id, doc.id, "ttc", "499.800", "Client sent the corrected invoice by phone"); s.commit()
    v = ps.latest_verification(s, r.id)
    assert v.status in ("verified", "warning") and "arith_total" in v.checks_json and "accountant_correction" in v.checks_json
    assert c.old_value == "520.000" and c.new_value == "499.800" and c.by_id == acc.id and "phone" in c.reason
    data, _ = ps._data_of(s, doc.id)
    assert data.value("ttc") == "499.800" and data.fields["ttc"].origin == "accountant" and data.corrected == ["ttc"]


def test_modifications_are_listed_and_audited_without_values(s):
    acc, r, doc = bad_request(s)
    ps.correct_field(s, acc, r.id, doc.id, "ttc", "499.800", "Corrected invoice received"); s.commit()
    assert [(c.field, c.old_value, c.new_value) for c in ps.list_corrections(s, acc, r.id)] == [("ttc", "520.000", "499.800")]
    ev = [e for e in svc.recent_audit(s, acc, r.id) if e.action == "extraction_corrected"]
    assert ev and "499.800" not in ev[0].detail and "ttc" in ev[0].detail
    assert "documents used: bad.pdf" in [e for e in svc.recent_audit(s, acc, r.id) if e.action == "verification"][0].detail


def test_latest_correction_wins_and_history_is_kept(s):
    acc, r, doc = bad_request(s)
    ps.correct_field(s, acc, r.id, doc.id, "ttc", "499.800", "first fix"); s.commit()
    ps.correct_field(s, acc, r.id, doc.id, "ttc", "499.801", "second fix"); s.commit()
    assert ps._data_of(s, doc.id)[0].value("ttc") == "499.801"
    assert len(s.scalars(select(FieldCorrection)).all()) == 2


@pytest.mark.parametrize("field,value,reason,msg", [("ttc", "abc", "valid reason", "not valid"), ("ttc", "", "valid reason", "corrected value"),
                                                     ("ttc", "499.8", "no", "Explain"), ("password", "x", "valid reason", "cannot be corrected"),
                                                     ("ttc", "520.000", "valid reason", "unchanged"), ("invoice_date", "31/02/2026", "valid reason", "not valid")])
def test_invalid_corrections_are_refused(s, field, value, reason, msg):
    acc, r, doc = bad_request(s)
    with pytest.raises(ValueError, match=msg):
        ps.correct_field(s, acc, r.id, doc.id, field, value, reason)
    assert s.scalars(select(FieldCorrection)).all() == []


def test_closed_request_must_be_reopened_first_and_permissions_hold(s):
    acc, r, doc = bad_request(s)
    _, cli, other = users(s)
    for u in (cli, other):
        with pytest.raises(PermissionDenied):
            ps.correct_field(s, u, r.id, doc.id, "ttc", "499.800", "valid reason")
    am.decide(s, acc, r.id, "reject", "Totals are wrong and not fixed.", reviewed=True); s.commit()
    with pytest.raises(ValueError, match="closed"):
        ps.correct_field(s, acc, r.id, doc.id, "ttc", "499.800", "valid reason")


def test_corrections_flow_into_exports_and_journal_entries(s):
    from backend import exports
    acc, r, doc = bad_request(s)
    ps.correct_field(s, acc, r.id, doc.id, "ttc", "499.800", "Corrected invoice received"); s.commit()
    rows = exports.journal_rows(s, acc, approved_only=False)
    assert {x[3] for x in rows} >= {"401"} and sum(float(x[6] or 0) for x in rows) == sum(float(x[7] or 0) for x in rows) == 499.8
