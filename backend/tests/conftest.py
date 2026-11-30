"""Shared test doubles. These replace storage/transport only; they are never used by the app."""
import pytest

from app.core import config

FAKE_SD_KEY = "sd_test_key_1234567890"
FAKE_GROQ_KEY = "gsk_test_key_1234567890"
FAKE_GEMINI_KEY = "AIza_test_key_1234567890"


@pytest.fixture(autouse=True)
def test_secrets(monkeypatch):
    """Never use real keys in unit tests."""
    s = config.get_settings()
    monkeypatch.setattr(s, "scrapingdog_api_key", FAKE_SD_KEY)
    monkeypatch.setattr(s, "groq_api_key", FAKE_GROQ_KEY)
    monkeypatch.setattr(s, "gemini_api_key", FAKE_GEMINI_KEY)
    yield


class MemorySDStore:
    def __init__(self):
        self.cache, self.calls = {}, []

    async def cache_get(self, key, min_created):
        return self.cache.get(key)

    async def cache_put(self, key, api, params, response):
        self.cache[key] = response

    async def log_call(self, rec):
        self.calls.append(rec)
        return len(self.calls)
