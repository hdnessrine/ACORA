"""ai_engine error mapping (no network: the SDK call is replaced) and the demo-inbox loader."""
import asyncio

import pytest
from sqlalchemy import select

from backend import ai_engine as ai
from backend.demo_data import load_demo_inbox
from backend import request_service as svc
from database.models import Request
from tests.test_requests import s, users  # noqa: F401


def test_check_connection_success(monkeypatch):
    async def ok(prompt, system_prompt, model=""): return "OK"
    monkeypatch.setattr(ai, "_ask_async", ok)
    r = ai.check_connection()
    assert r.ok and "OK" in r.message


@pytest.mark.parametrize("exc,expect", [(asyncio.TimeoutError(), "Timeout"), (ConnectionError("boom"), "ConnectionError")])
def test_check_connection_reports_failures_never_success(monkeypatch, exc, expect):
    async def fail(prompt, system_prompt, model=""): raise exc
    monkeypatch.setattr(ai, "_ask_async", fail)
    r = ai.check_connection()
    assert not r.ok and expect in r.message


def test_check_connection_empty_reply_is_failure(monkeypatch):
    async def empty(prompt, system_prompt, model=""): return ""
    monkeypatch.setattr(ai, "_ask_async", empty)
    assert not ai.check_connection().ok


def test_ask_claude_times_out(monkeypatch):
    async def slow(prompt, system_prompt, model=""): await asyncio.sleep(5); return "late"
    monkeypatch.setattr(ai, "_ask_async", slow)
    object.__setattr__(ai.settings, "timeout", 0.05)
    try:
        with pytest.raises(asyncio.TimeoutError):
            ai.ask_claude("hi")
    finally:
        object.__setattr__(ai.settings, "timeout", 90.0)


def test_ai_tools_are_disabled_by_design():
    """Security property: the agent can never use tools (read files, run commands) on untrusted content."""
    import inspect
    src = inspect.getsource(ai)
    assert src.count("tools=[], allowed_tools=[]") >= 2 and "bypassPermissions" not in src


def test_demo_inbox_loader_creates_five_requests_with_valid_documents(s):
    acc, _, _ = users(s)
    assert load_demo_inbox(s, acc) == 5
    s.commit()
    reqs = svc.list_requests(s, acc)
    assert len(reqs) == 5 and sum(len(r.documents) for r in reqs) == 3
    assert all(r.status == "received" and r.channel == "email" and "@" in r.sender for r in reqs)
    assert load_demo_inbox(s, acc) == 0                      # loading twice never duplicates (Message-ID)
    s.commit(); assert len(svc.list_requests(s, acc)) == 5


# ---- Anthropic API backend (fake client: no network, no key) ----------------------------------
class _Block:
    def __init__(self, text): self.type, self.text = "text", text


class _FakeAPI:
    def __init__(self, reply="OK", exc=None): self.calls, self.reply, self.exc = [], reply, exc
    @property
    def messages(self): return self
    def create(self, **kw):
        self.calls.append(kw)
        if self.exc: raise self.exc
        return type("R", (), {"content": [_Block(self.reply)]})()


def test_backend_selection_from_environment(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False); monkeypatch.delenv("ACORA_AI_BACKEND", raising=False)
    assert not ai.use_api_backend()                                            # default: Claude Code login
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x"); assert ai.use_api_backend()   # key present: direct API
    monkeypatch.setenv("ACORA_AI_BACKEND", "claude_code"); assert not ai.use_api_backend()


def test_api_mode_sends_system_prompt_model_and_never_any_tools(monkeypatch):
    fake = _FakeAPI("{\"ok\": true}")
    monkeypatch.setattr(ai, "_anthropic_client", lambda: fake)
    monkeypatch.setenv("ACORA_AI_BACKEND", "api")
    monkeypatch.setattr(ai.settings.__class__, "model_for", lambda self, task: "claude-haiku-5-5" if task == "classify" else "")
    assert ai.ask_claude("hello", "SYS", task="classify") == "{\"ok\": true}"
    call = fake.calls[0]
    assert call["system"] == "SYS" and call["model"] == "claude-haiku-5-5" and "tools" not in call and call["max_tokens"] > 0
    ai.ask_claude("again", "SYS", task="extract")
    assert fake.calls[1]["model"] == ai.settings.api_model                     # falls back to the default API model


def test_api_mode_vision_sends_an_image_block(monkeypatch):
    fake = _FakeAPI("TEXT")
    monkeypatch.setattr(ai, "_anthropic_client", lambda: fake)
    monkeypatch.setenv("ACORA_AI_BACKEND", "api")
    assert ai.ask_claude_vision(b"\x89PNG-bytes", "image/png") == "TEXT"
    blocks = fake.calls[0]["messages"][0]["content"]
    assert blocks[0]["type"] == "image" and blocks[0]["source"]["media_type"] == "image/png" and "tools" not in fake.calls[0]


def test_api_mode_maps_timeouts_and_reports_errors(monkeypatch):
    import anthropic, httpx
    monkeypatch.setenv("ACORA_AI_BACKEND", "api")
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    monkeypatch.setattr(ai, "_anthropic_client", lambda: _FakeAPI(exc=anthropic.APITimeoutError(request=req)))
    with pytest.raises(asyncio.TimeoutError):
        ai.ask_claude("x")
    assert "Timeout" in ai.check_connection().message                          # reported, never faked as success
    monkeypatch.setattr(ai, "_anthropic_client", lambda: _FakeAPI(exc=ConnectionError("down")))
    r = ai.check_connection()
    assert not r.ok and "ConnectionError" in r.message
