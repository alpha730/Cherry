"""Low-level Scrapingdog transport. The ONLY place in the codebase that issues web-data requests.

`raw_get` does no caching or logging; the higher-level client (client.py) wraps it with
concurrency limits, retries, cache and call logging. verify_apis.py uses raw_get directly
because it must store nothing.
"""
from typing import Any, Literal

import httpx

from app.core.config import get_settings

Api = Literal["amazon_product", "amazon_search", "google_shopping", "google_ai_mode", "chatgpt", "scrape", "account"]

ENDPOINTS: dict[str, str] = {
    "amazon_product": "/amazon/product",
    "amazon_search": "/amazon/search",
    "google_shopping": "/google_shopping",
    "google_ai_mode": "/google/ai_mode",
    "chatgpt": "/chatgpt",
    "scrape": "/scrape",
    "account": "/account",  # plan usage; costs no credits
}

# Default locale params per API (context section 5). Caller params override these.
DEFAULT_PARAMS: dict[str, dict[str, str]] = {
    "amazon_product": {"domain": "in", "country": "in"},
    "amazon_search": {"domain": "in", "country": "in", "page": "1"},
    "google_shopping": {"country": "in", "domain": "google.co.in"},
    "google_ai_mode": {"country": "in"},
    "chatgpt": {},
    "scrape": {"dynamic": "false"},
    "account": {},
}


def build_params(api: Api, params: dict[str, Any]) -> dict[str, Any]:
    """Public params (no api_key). This is what gets hashed and stored."""
    return {**DEFAULT_PARAMS[api], **params}


async def raw_get(http: httpx.AsyncClient, api: Api, params: dict[str, Any]) -> httpx.Response:
    s = get_settings()
    if not s.scrapingdog_api_key:
        raise RuntimeError("SCRAPINGDOG_API_KEY is not set")
    url = s.scrapingdog_base_url + ENDPOINTS[api]
    full = {"api_key": s.scrapingdog_api_key, **build_params(api, params)}
    return await http.get(url, params=full, timeout=s.scrapingdog_timeout_s)
