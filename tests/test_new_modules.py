"""Tests for client files, recommendation, PDF report, webhook, drop folder, reporting, assistant, business plan, i18n, settings page."""
import hashlib
import hmac
import http.server
import json
import threading
from decimal import Decimal

import pytest
from sqlalchemy import select
from streamlit.testing.v1 import AppTest

from backend import assistant, business_plan as bp, client_service as cs, mail_intake, recommendation, reporting, report_pdf, webhooks
from tests.sample_data import load_sample_inbox
from database.database import session_scope
from database.models import User
from frontend.i18n import t
import frontend.i18n as i18n


from tests.test_requests import s  # noqa: F401


@pytest.fixture()
def inbox_data(s, tmp_path, monkeypatch):
    monkeypatch.setenv("ACORA_DROP_FOLDER", str(tmp_path / "drop"))
    u = s.scalars(select(User).where(User.name.like("Amira%"))).one()
    load_sample_inbox(s, u); s.commit()
    return s, u


def test_client_files_and_creation(inbox_data):
    s, u = inbox_data
    c = cs.create_client(s, u, "Test Client", "CLI-900", "t@c.example")
    files = cs.client_files(s, u)
    assert any(f.client.reference == "CLI-900" for f in files)
    with pytest.raises(ValueError):
        cs.create_client(s, u, "", "X", "")
    assert cs.client_requests(s, u, c.id) == []


def test_recommendation_and_pdf(inbox_data):
    s, u = inbox_data
    from backend import request_service as svc
    rid = svc.list_requests(s, u)[0].id
    rec = recommendation.recommend(s, svc.get_request(s, u, rid))
    assert rec.title and rec.tone
    assert report_pdf.verification_report(s, u, rid)[:4] == b"%PDF"


def test_reporting_and_export(inbox_data):
    s, u = inbox_data
    rep = reporting.financial_report(s, u, include_pending=True)
    assert "currencies" in rep
    assert reporting.report_xlsx(rep)[:2] == b"PK"


def test_assistant_uses_injected_llm_and_is_masked(inbox_data):
    s, u = inbox_data
    seen = {}
    def fake(prompt, system):
        seen["p"] = prompt
        return "ok answer"
    assert assistant.answer(s, u, "what is pending?", llm=fake) == "ok answer"
    assert "@" not in seen["p"].split("<data>")[-1] or "[EMAIL" in seen["p"]


def test_drop_folder_import_and_failure(inbox_data, tmp_path):
    s, u = inbox_data
    from tests.sample_data import sample_emails
    d = mail_intake.drop_folder(); d.mkdir(parents=True, exist_ok=True)
    (d / "a.eml").write_bytes(sample_emails("new@client.example", "Client", "z")[0]); (d / "bad.eml").write_bytes(b"junk")
    res = mail_intake.import_drop_folder(s, u)
    assert res["failed"] == 1 and res["imported"] + res["duplicates"] >= 1


def test_webhook_signed_and_https_only(monkeypatch):
    got = {}
    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            got["b"] = self.rfile.read(int(self.headers["Content-Length"])); got["sig"] = self.headers["X-ACORA-Signature"]
            self.send_response(200); self.end_headers()
        def log_message(self, *a): pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.handle_request, daemon=True).start()
    monkeypatch.setenv("ACORA_WEBHOOK_URL", f"http://127.0.0.1:{srv.server_port}/h"); monkeypatch.setenv("ACORA_WEBHOOK_SECRET", "k")
    webhooks.emit("decision_approve", "REQ-1", "approved", "CLI-1", sync=True)
    assert hmac.compare_digest(got["sig"], hmac.new(b"k", got["b"], hashlib.sha256).hexdigest())
    assert "amount" not in got["b"].decode()
    monkeypatch.setenv("ACORA_WEBHOOK_URL", "http://example.com/h")          # plain http to a remote host is refused
    got.clear(); webhooks.emit("decision_approve", "REQ-1", "approved", "CLI-1", sync=True)
    assert not got


def test_business_plan_numbers_are_calculated():
    i = bp.PlanInputs(business_name="Shop X", activity="shop", year1_revenue=Decimal("100000"), growth_pct=Decimal("10"), variable_cost_pct=Decimal("40"), fixed_costs_year=Decimal("30000"))
    rows = bp.projection(i)
    assert rows[1]["revenue"] == Decimal("110000.00") and bp.break_even_revenue(i) == Decimal("50000.00")


def test_translation_only_outside_english(monkeypatch):
    import streamlit as st
    st.session_state["lang"] = "en"
    assert t("Inbox") == "Inbox"
    st.session_state["lang"] = "fr"
    assert t("Inbox") != "Inbox" and t("never-translated text") == "never-translated text"
    st.session_state["lang"] = "en"


def test_settings_page_renders_without_secrets(inbox_data, monkeypatch):
    s, u = inbox_data
    monkeypatch.setenv("ACORA_WEBHOOK_SECRET", "SUPERSECRETVALUE")
    at = AppTest.from_file(str(__import__("pathlib").Path(__file__).resolve().parent.parent / "main.py"), default_timeout=60); at.session_state["auth_user_id"] = u.id; at.session_state["nav"] = "Settings"; at.run()
    assert not at.exception
    assert "SUPERSECRETVALUE" not in str(at.markdown)
