"""Fix-step resilience: full free chains, fresh-connection retry, network errors not fatal, per-key quota state,
friendly errors."""
from datetime import UTC, datetime, timedelta

import httpx

from app.core import config
from app.core.config import route_targets
from app.llm import ratelimit
from app.llm.providers import ProviderError, post_json
from app.pipeline.fixer import BUSY_MESSAGE, GENERIC_FAILURE, public_error
from tests.test_llm_router import Out, router_with, routes  # noqa: F401  (fixture)

FULL = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b", "gemini-3.1-flash-lite", "gemma-4-31b-it",
        "gemini-3.6-flash", "gemini-3.8-flash", "gemini-4-hydrogen"]


def test_fix_routes_use_every_free_model_even_in_dev_mode(monkeypatch):
    monkeypatch.setattr(config.get_settings(), "dev_mode", True)
    fixer = ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemma-4-31b-it", "gemini-3.6-flash",
             "gemini-3.8-flash", "gemini-4-hydrogen", "openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"]
    for job, want in (("fixer", fixer), ("claim_verifier", FULL), ("mention_check", FULL)):
        models = [m for _, m in route_targets(job)]
        assert models[:len(want)] == want
        tail = models[len(want):]
        assert all(m.endswith(":free") for m in tail) and len(tail) == 2  # OpenRouter :free last
    # other routes still drop the premium Flash models in DEV_MODE
    assert "gemini-3.6-flash" not in [m for _, m in route_targets("persona")]


async def test_local_protocol_error_is_retried_once_on_a_fresh_connection(monkeypatch):
    def broken(req):
        raise httpx.LocalProtocolError("Can't send data when our state is ERROR")
    shared = httpx.AsyncClient(transport=httpx.MockTransport(broken))
    fresh_hits = []

    class Fresh(httpx.AsyncClient):  # the brand-new client post_json opens for the retry
        def __init__(self, *a, **kw):
            super().__init__(transport=httpx.MockTransport(lambda r: fresh_hits.append(r) or httpx.Response(200, json={"ok": 1})))
    monkeypatch.setattr(httpx, "AsyncClient", Fresh)
    r = await post_json("groq", "m", shared, "https://api.example.test/chat", json={"a": 1})
    assert r.status_code == 200 and len(fresh_hits) == 1


async def test_timeout_is_not_retried_by_post_json():
    def slow(req):
        raise httpx.ReadTimeout("slow")
    shared = httpx.AsyncClient(transport=httpx.MockTransport(slow))
    try:
        await post_json("groq", "m", shared, "https://api.example.test/chat", json={})
        raise AssertionError("expected a timeout")
    except httpx.TimeoutException:
        pass


async def test_network_error_keeps_the_model_for_the_next_pass(routes, monkeypatch):
    monkeypatch.setattr(config.get_settings(), "llm_retry_waits_s", [0.0])
    r, calls = router_with({"m-primary": [ProviderError("groq", "m-primary", "network LocalProtocolError"),
                                          '{"ok": true, "word": "back"}'],
                            "m-backup": [ProviderError("gemini", "m-backup", "http", 503),
                                         ProviderError("gemini", "m-backup", "http", 503)]})
    obj, meta = await r.run_structured("job", "s", "u", Out)
    assert meta.model == "m-primary" and calls == ["m-primary", "m-backup", "m-primary"]


class Store:
    def __init__(self, rows):
        self.rows = rows


def test_quota_state_is_keyed_by_a_hash_of_the_api_key(monkeypatch):
    s = config.get_settings()
    monkeypatch.setattr(s, "groq_api_key", "gsk_old_key_aaaaaaaaaaaaaaaaaaaa")
    old = ratelimit.tagged_model("groq", "openai/gpt-oss-120b")
    assert old.startswith("openai/gpt-oss-120b@") and "gsk" not in old and len(old.split("@")[1]) == 8
    assert ratelimit.untag_model("groq", old) == "openai/gpt-oss-120b"
    monkeypatch.setattr(s, "groq_api_key", "gsk_new_key_bbbbbbbbbbbbbbbbbbbb")  # key swapped
    assert ratelimit.untag_model("groq", old) is None  # the old key's exhaustion no longer applies
    assert ratelimit.untag_model("groq", "openai/gpt-oss-120b") is None  # rows from before tagging are ignored


async def test_supabase_store_loads_only_rows_of_the_current_key(monkeypatch):
    s = config.get_settings()
    monkeypatch.setattr(s, "gemini_api_key", "AIza_current_key_xxxxxxxxxxxxxxxx")
    until = (datetime.now(UTC) + timedelta(hours=3)).isoformat()
    rows = [{"provider": "gemini", "model": ratelimit.tagged_model("gemini", "gemma-4-31b-it"), "exhausted_until": until},
            {"provider": "gemini", "model": "gemini-3.1-flash-lite@deadbeef", "exhausted_until": until},
            {"provider": "gemini", "model": "gemini-3.5-flash-lite", "exhausted_until": until}]

    class Q:
        def select(self, *_): return self
        def gt(self, *_): return self
        async def execute(self):
            return type("R", (), {"data": rows})()

    class DB:
        def table(self, _): return Q()

    async def fake_client():
        return DB()
    import app.core.supabase as sb
    monkeypatch.setattr(sb, "get_service_client", fake_client)
    active = await ratelimit.SupabaseQuotaStore().load_active()
    assert list(active) == [("gemini", "gemma-4-31b-it")]


def test_ui_never_gets_a_raw_error():
    raw = ("LLMAllFailed: all LLM targets failed for claim_verifier: openai/gpt-oss-120b: network LocalProtocolError | "
           "gemma-4-31b-it: provider unavailable (HTTP 503) | gemini-3.5-flash-lite: daily limit reached "
           "(gemini:gemini-3.5-flash-lite exhausted until 2026-12-01T07:59:58+00:00)")
    msg, details = public_error(raw)
    assert msg == BUSY_MESSAGE
    assert [(d.model, d.status) for d in details] == [
        ("openai/gpt-oss-120b", "connection error"), ("gemma-4-31b-it", "unavailable (HTTP 503)"),
        ("gemini-3.5-flash-lite", "out of free requests for today")]
    assert all("exhausted until" not in d.status and "LocalProtocolError" not in d.status for d in details)
    assert public_error("KeyError: 'x'") == (GENERIC_FAILURE, [])
    assert public_error(BUSY_MESSAGE) == (BUSY_MESSAGE, [])
