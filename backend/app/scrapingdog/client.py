"""Scrapingdog client — the only way the app fetches web data.

Every call: secret-free params -> cache lookup (api_cache, < TTL) -> concurrency-capped request with
2 retries + exponential backoff on 429 / timeout / 5xx -> response redacted (Scrapingdog echoes our
api_key inside links such as product_api_link) -> cached -> logged to api_calls.
"""
import asyncio
import hashlib
import json
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from collections.abc import Callable
from typing import Any, Protocol

import httpx

from app.core.config import get_settings
from app.core.redact import redact, strip_secret_params
from app.scrapingdog.http import Api, build_params, raw_get

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------- errors
def credits_for(api: Api, params: dict) -> int:
    """Credits a successful call costs. The web-scraping API charges more for JS rendering (dynamic=true)."""
    table = get_settings().scrapingdog_credits
    if api == "scrape" and str(params.get("dynamic", "")).lower() == "true":
        return table.get("scrape_dynamic", 10)
    return table.get(api, 0)


class ScrapingdogError(RuntimeError):
    def __init__(self, api: str, message: str, status: int | None = None):
        super().__init__(f"{api}: {message}")
        self.api, self.status = api, status


class ScrapingdogRateLimited(ScrapingdogError): ...
class ScrapingdogTimeout(ScrapingdogError): ...
class ScrapingdogHTTPError(ScrapingdogError): ...
class ScrapingdogEmptyResponse(ScrapingdogError): ...


# ---------------------------------------------------------------- persistence
@dataclass
class CallRecord:
    api: str
    params: dict
    cache_key: str
    cached: bool
    credits: int
    latency_ms: int
    status: int | None
    error: str | None
    audit_id: str | None
    user_id: str | None


class ScrapingdogStore(Protocol):
    async def cache_get(self, cache_key: str, min_created: datetime) -> dict | None: ...
    async def cache_put(self, cache_key: str, api: str, params: dict, response: dict) -> None: ...
    async def log_call(self, rec: CallRecord) -> int | None: ...


class SupabaseScrapingdogStore:
    async def _db(self):
        from app.core.supabase import get_service_client
        return await get_service_client()

    async def cache_get(self, cache_key: str, min_created: datetime) -> dict | None:
        db = await self._db()
        res = await (db.table("api_cache").select("response").eq("cache_key", cache_key)
                     .gte("created_at", min_created.isoformat()).limit(1).execute())
        return res.data[0]["response"] if res.data else None

    async def cache_put(self, cache_key: str, api: str, params: dict, response: dict) -> None:
        db = await self._db()
        await db.table("api_cache").upsert(
            {"cache_key": cache_key, "api": api, "params": params, "response": response,
             "created_at": datetime.now(UTC).isoformat()}, on_conflict="cache_key").execute()

    async def log_call(self, rec: CallRecord) -> int | None:
        db = await self._db()
        res = await db.table("api_calls").insert({
            "api": rec.api, "params": rec.params, "cache_key": rec.cache_key, "cached": rec.cached,
            "credits": rec.credits, "latency_ms": rec.latency_ms, "status": rec.status,
            "error": rec.error, "audit_id": rec.audit_id, "user_id": rec.user_id,
        }).execute()
        return res.data[0]["id"] if res.data else None


# ------------------------------------------------------------------- helpers
def cache_key_for(api: str, public_params: dict) -> str:
    """Hash of api + secret-free params. Secrets are stripped again defensively."""
    clean = strip_secret_params(public_params)
    payload = json.dumps({"api": api, "params": clean}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def sanitize_response(obj: Any) -> Any:
    """Redact secrets in every string and drop inline data: URIs (base64 thumbnails, 10-16 KB each)."""
    if isinstance(obj, dict):
        return {k: sanitize_response(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [sanitize_response(v) for v in obj]
    if isinstance(obj, str):
        if obj.startswith("data:"):
            return None
        return redact(obj)
    return obj


def is_empty(data: Any) -> bool:
    return isinstance(data, dict) and not any(v not in (None, "", [], {}) for v in data.values())


@dataclass
class SDResult:
    data: Any
    cached: bool
    credits: int
    latency_ms: int
    api_call_id: int | None


# -------------------------------------------------------------------- client
class ScrapingdogClient:
    def __init__(self, store: ScrapingdogStore, http: httpx.AsyncClient | None = None,
                 sleep=asyncio.sleep) -> None:
        s = get_settings()
        self.store = store
        self.http = http or httpx.AsyncClient()
        self.sem = asyncio.Semaphore(s.scrapingdog_concurrency)
        self._sleep = sleep
        # audit_id -> callback(credits). Fired for every logged call, so the live credit meter
        # counts exactly what api_calls records (including calls that finish in the background).
        self.credit_listeners: dict[str, Callable[[int], None]] = {}

    async def aclose(self) -> None:
        await self.http.aclose()

    async def call(self, api: Api, params: dict, *, audit_id: str | None = None,
                   user_id: str | None = None, use_cache: bool = True,
                   max_retries: int | None = None, cache_max_age_h: float | None = None) -> SDResult:
        """cache_max_age_h: accept a cached response only if younger than this (default: the 24 h cache TTL)."""
        s = get_settings()
        public = strip_secret_params(build_params(api, params))
        key = cache_key_for(api, public)

        if use_cache:
            min_created = datetime.now(UTC) - timedelta(hours=min(s.api_cache_ttl_hours, cache_max_age_h or s.api_cache_ttl_hours))
            try:
                hit = await self.store.cache_get(key, min_created)
            except Exception:
                log.exception("api_cache read failed; calling Scrapingdog")
                hit = None
            if hit is not None:
                call_id = await self._log(CallRecord(api, public, key, True, 0, 0, 200, None, audit_id, user_id))
                return SDResult(hit, True, 0, 0, call_id)

        attempts = (s.scrapingdog_max_retries if max_retries is None else max_retries) + 1
        # Real cost of web-scraping calls: Scrapingdog's /account usage (free) before and after. Their cost depends
        # on the site (plain Amazon pages cost 10, a PDF 1), so a fixed table would lie on the credit meter.
        used_before = await self._used() if api == "scrape" else None
        last_err: ScrapingdogError | None = None
        t0 = time.perf_counter()
        for attempt in range(attempts):
            status: int | None = None
            try:
                async with self.sem:
                    resp = await raw_get(self.http, api, params)
                status = resp.status_code
                if status == 429:
                    raise ScrapingdogRateLimited(api, "HTTP 429 (concurrency/plan limit)", 429)
                if status >= 500:
                    raise ScrapingdogHTTPError(api, f"HTTP {status}", status)
                if status == 400 and "try again" in resp.text.lower():
                    # Scrapingdog's transient upstream failure ("Something went wrong, please try again")
                    raise ScrapingdogHTTPError(api, f"HTTP 400 transient: {redact(resp.text[:200])}", 503)
                if status != 200:
                    # 4xx other than 429 is not retryable
                    err = ScrapingdogHTTPError(api, f"HTTP {status}: {redact(resp.text[:300])}", status)
                    await self._log(CallRecord(api, public, key, False, 0, _ms(t0), status, str(err), audit_id, user_id))
                    raise err
                try:
                    data = sanitize_response(resp.json())
                except ValueError:
                    data = {"html": redact(resp.text)} if api == "scrape" else None
                    if data is None:
                        raise ScrapingdogHTTPError(api, "non-JSON body", status)
                if is_empty(data):
                    raise ScrapingdogEmptyResponse(api, "HTTP 200 with an empty body", status)
            except httpx.TimeoutException:
                last_err = ScrapingdogTimeout(api, f"timeout after {s.scrapingdog_timeout_s:.0f}s")
            except (ScrapingdogRateLimited, ScrapingdogEmptyResponse) as e:
                last_err = e
            except ScrapingdogHTTPError as e:
                if e.status is not None and 400 <= e.status < 500:
                    raise
                last_err = e
            except httpx.HTTPError as e:
                last_err = ScrapingdogHTTPError(api, f"{type(e).__name__}")
            else:
                credits = credits_for(api, public)
                if used_before is not None and (used_after := await self._used()) is not None and used_after >= used_before:
                    credits = used_after - used_before  # measured (other calls running at the same time would add in)
                call_id = await self._log(CallRecord(api, public, key, False, credits, _ms(t0), status, None, audit_id, user_id))
                try:
                    await self.store.cache_put(key, api, public, data)
                except Exception:
                    log.exception("api_cache write failed")
                return SDResult(data, False, credits, _ms(t0), call_id)

            if attempt < attempts - 1:
                await self._sleep(2 ** attempt)  # 1 s, 2 s
        assert last_err is not None
        await self._log(CallRecord(api, public, key, False, 0, _ms(t0), last_err.status, str(last_err), audit_id, user_id))
        raise last_err

    async def _log(self, rec: CallRecord) -> int | None:
        rec.params = strip_secret_params(rec.params)
        rec.error = redact(rec.error) if rec.error else None
        if rec.audit_id and rec.credits and rec.audit_id in self.credit_listeners:
            self.credit_listeners[rec.audit_id](rec.credits)
        try:
            return await self.store.log_call(rec)
        except Exception:
            log.exception("api_calls insert failed")
            return None

    async def _used(self) -> int | None:
        """requestUsed from /account (no credits), or None if unavailable."""
        try:
            v = (await self.account()).get("requestUsed")
            return v if isinstance(v, int) else None
        except Exception:
            return None

    # ------------------------------------------------------------ API methods
    async def account(self) -> Any:
        """Plan usage from Scrapingdog's /account endpoint. Never cached (it must be live), response redacted."""
        resp = await raw_get(self.http, "account", {})
        if resp.status_code != 200:
            raise ScrapingdogHTTPError("account", f"HTTP {resp.status_code}: {redact(resp.text[:200])}", resp.status_code)
        return sanitize_response(resp.json())

    async def amazon_product(self, asin: str, **kw) -> SDResult:
        return await self.call("amazon_product", {"asin": asin}, **kw)

    async def amazon_search(self, query: str, page: int = 1, **kw) -> SDResult:
        return await self.call("amazon_search", {"query": query, "page": str(page)}, **kw)

    async def google_shopping(self, query: str, **kw) -> SDResult:
        return await self.call("google_shopping", {"query": query}, **kw)

    async def google_ai_mode(self, query: str, **kw) -> SDResult:
        return await self.call("google_ai_mode", {"query": query}, **kw)

    async def chatgpt(self, prompt: str, **kw) -> SDResult:
        return await self.call("chatgpt", {"prompt": prompt}, **kw)

    async def scrape(self, url: str, **kw) -> SDResult:
        """Only for resolving short amzn.in links."""
        return await self.call("scrape", {"url": url}, **kw)


def _ms(t0: float) -> int:
    return int((time.perf_counter() - t0) * 1000)


_client: ScrapingdogClient | None = None


def get_scrapingdog() -> ScrapingdogClient:
    global _client
    if _client is None:
        _client = ScrapingdogClient(SupabaseScrapingdogStore())
    return _client
