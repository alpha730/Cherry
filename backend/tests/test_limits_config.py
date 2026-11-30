"""GROQ/GEMINI/OPENROUTER_LIMITS are optional, quote-tolerant, and never crash startup."""
import logging

from app.core.config import DEFAULT_LIMITS, Settings


def _settings(monkeypatch, **env):
    for k in ("GROQ_LIMITS", "GEMINI_LIMITS", "OPENROUTER_LIMITS"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return Settings(_env_file=None)


def test_unset_uses_measured_defaults(monkeypatch):
    s = _settings(monkeypatch)
    assert s.gemini_limits["gemma-4-31b-it"].rpd == 14400
    assert set(s.groq_limits) == set(DEFAULT_LIMITS["groq"])
    assert s.openrouter_limits["nvidia/nemotron-3-ultra-550b-a55b:free"].rpd == 50


def test_quotes_and_whitespace_are_tolerated_and_merge_over_defaults(monkeypatch):
    s = _settings(monkeypatch, GROQ_LIMITS='  \'{"openai/gpt-oss-120b": {"rpm": 7, "tpm": 900, "rpd": 11}}\'  ',
                  GEMINI_LIMITS='"{"gemma-4-31b-it": {"rpm": 3}}"\n')
    assert s.groq_limits["openai/gpt-oss-120b"].rpm == 7
    assert s.gemini_limits["gemma-4-31b-it"].rpm == 3
    assert "qwen/qwen3.8-27b" in s.groq_limits  # defaults kept for models not given


def test_bad_value_warns_without_the_value_and_falls_back(monkeypatch, caplog):
    secretish = "{not json SENTINEL-123"
    with caplog.at_level(logging.WARNING):
        s = _settings(monkeypatch, GROQ_LIMITS=secretish, OPENROUTER_LIMITS='{"x:free": {"rpm": -1}}')
    assert s.groq_limits["openai/gpt-oss-120b"].rpd == 1000
    assert "x:free" not in s.openrouter_limits
    msgs = [r.getMessage() for r in caplog.records]
    assert any("GROQ_LIMITS" in m for m in msgs) and any("OPENROUTER_LIMITS" in m for m in msgs)
    assert not any("SENTINEL" in m for m in msgs)
