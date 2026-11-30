import httpx
import pytest

from app.scrapingdog.client import (
    ScrapingdogClient,
    ScrapingdogEmptyResponse,
    ScrapingdogHTTPError,
    ScrapingdogRateLimited,
)
from tests.conftest import MemorySDStore


def make_client(handler):
    store = MemorySDStore()
    sleeps = []

    async def fake_sleep(s):
        sleeps.append(s)

    c = ScrapingdogClient(store, http=httpx.AsyncClient(transport=httpx.MockTransport(handler)), sleep=fake_sleep)
    return c, store, sleeps


async def test_success_logged_with_credits_then_cached():
    hits = []

    def handler(req):
        hits.append(req)
        return httpx.Response(200, json={"title": "T", "asin": "X"})

    c, store, _ = make_client(handler)
    r1 = await c.amazon_product("ASIN000001")
    assert (r1.cached, r1.credits) == (False, 1)
    r2 = await c.amazon_product("ASIN000001")
    assert (r2.cached, r2.credits) == (True, 0)
    assert len(hits) == 1  # second call served from api_cache
    assert [c.cached for c in store.calls] == [False, True]
    assert store.calls[0].credits == 1 and store.calls[0].status == 200


async def test_default_locale_params_sent():
    seen = {}

    def handler(req):
        seen.update(dict(req.url.params))
        return httpx.Response(200, json={"results": [{"asin": "A"}]})

    c, _, _ = make_client(handler)
    await c.amazon_search("mixer")
    assert seen["domain"] == "in" and seen["country"] == "in" and seen["page"] == "1"


async def test_retries_429_twice_with_backoff_then_raises():
    n = []

    def handler(req):
        n.append(1)
        return httpx.Response(429, json={"message": "limit"})

    c, store, sleeps = make_client(handler)
    with pytest.raises(ScrapingdogRateLimited):
        await c.google_shopping("q")
    assert len(n) == 3 and sleeps == [1, 2]
    assert store.calls[-1].credits == 0 and "429" in store.calls[-1].error


async def test_timeout_then_success():
    n = []

    def handler(req):
        n.append(1)
        if len(n) == 1:
            raise httpx.ReadTimeout("slow")
        return httpx.Response(200, json={"text_blocks": [{"snippet": "x"}]})

    c, _, sleeps = make_client(handler)
    r = await c.google_ai_mode("q")
    assert r.credits == 10 and sleeps == [1]


async def test_4xx_not_retried():
    n = []

    def handler(req):
        n.append(1)
        return httpx.Response(400, json={"message": "bad"})

    c, _, _ = make_client(handler)
    with pytest.raises(ScrapingdogHTTPError):
        await c.amazon_product("B")
    assert len(n) == 1


async def test_empty_200_is_an_error_not_cached():
    def handler(req):
        return httpx.Response(200, json={"conversation": [], "markdown": ""})

    c, store, _ = make_client(handler)
    with pytest.raises(ScrapingdogEmptyResponse):
        await c.chatgpt("hello")
    assert store.cache == {}
    assert store.calls[-1].credits == 0


async def test_transient_400_try_again_is_retried():
    n = []

    def handler(req):
        n.append(1)
        if len(n) == 1:
            return httpx.Response(400, json={"message": "Something went wrong, please try again", "status": 400})
        return httpx.Response(200, json={"shopping_results": [{"title": "x"}]})

    c, _, sleeps = make_client(handler)
    r = await c.google_shopping("q")
    assert len(n) == 2 and r.credits == 10


async def test_cache_max_age_narrows_the_cache_window():
    from datetime import UTC, datetime, timedelta
    seen = {}

    def handler(req):
        return httpx.Response(200, json={"markdown": "answer"})

    c, store, _ = make_client(handler)

    async def cache_get(key, min_created):
        seen["min_created"] = min_created
        return None
    store.cache_get = cache_get
    await c.google_ai_mode("q", cache_max_age_h=20)
    age = datetime.now(UTC) - seen["min_created"]
    assert timedelta(hours=19, minutes=59) < age < timedelta(hours=20, minutes=1)
    await c.google_ai_mode("q")  # default: the 24 h TTL
    age = datetime.now(UTC) - seen["min_created"]
    assert age > timedelta(hours=23)
