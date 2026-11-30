"""Secrets must never reach logs, api_calls.params, api_cache keys/params, or cached responses."""
import json
import logging

import httpx

from app.core.logging import setup_logging
from app.scrapingdog.client import ScrapingdogClient, cache_key_for
from tests.conftest import FAKE_GEMINI_KEY, FAKE_GROQ_KEY, FAKE_SD_KEY, MemorySDStore

ALL_KEYS = (FAKE_SD_KEY, FAKE_GROQ_KEY, FAKE_GEMINI_KEY)


def test_http_loggers_pinned_to_warning():
    setup_logging()
    for name in ("httpx", "httpcore"):
        assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING


async def test_no_secret_in_params_cache_key_or_response(caplog):
    setup_logging()
    caplog.set_level(logging.DEBUG)
    sent_urls = []

    def handler(req):
        sent_urls.append(str(req.url))
        # Scrapingdog really echoes the key inside links (results[].product_api_link)
        return httpx.Response(200, json={"results": [{
            "asin": "B0X",
            "product_api_link": f"https://api.scrapingdog.com/amazon/product?api_key={FAKE_SD_KEY}&asin=B0X",
            "thumbnail": "data:image/webp;base64,AAAA",
        }]})

    store = MemorySDStore()
    c = ScrapingdogClient(store, http=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    await c.amazon_search("mixer grinder")

    assert FAKE_SD_KEY in sent_urls[0]  # the key IS sent to Scrapingdog...
    rec = store.calls[0]
    stored = json.dumps({"params": rec.params, "key": rec.cache_key, "cache": store.cache, "err": rec.error})
    for k in ALL_KEYS:  # ...but stored nowhere
        assert k not in stored
    assert "api_key" not in rec.params
    assert "data:image" not in stored
    for k in ALL_KEYS:
        assert k not in caplog.text


def test_cache_key_ignores_api_key_param():
    assert cache_key_for("amazon_product", {"asin": "A", "api_key": FAKE_SD_KEY}) == \
        cache_key_for("amazon_product", {"asin": "A"})


def test_access_log_masks_sse_token():
    import logging
    from app.core.logging import QuerySecretFilter
    rec = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
                            ("127.0.0.1:1", "GET", "/audits/x/stream?access_token=eyJabc.def.ghi&after=3", "1.1", 200), None)
    QuerySecretFilter().filter(rec)
    out = rec.getMessage()
    assert "eyJabc" not in out and "access_token=***" in out and "after=3" in out
