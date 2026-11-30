"""Per-(provider, model) rate limiting.

Groq and Gemini both limit per MODEL, so every bucket, counter and exhaustion flag is keyed by
(provider, model). For each model with limits in config:
  * requests-per-minute and tokens-per-minute token buckets: callers `await acquire()` and
    queue here instead of hitting HTTP 429;
  * an in-memory requests-per-day counter;
  * a persisted "exhausted until" flag, set when the provider returns a 429 that says the
    DAILY limit is hit, so a backend restart does not keep retrying that model.
Limits come only from config (GROQ_LIMITS / GEMINI_LIMITS); there are no defaults.
"""
import asyncio
import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

from app.core.config import ModelLimits, get_settings, model_limits

log = logging.getLogger(__name__)

Key = tuple[str, str]  # (provider, model)


class RateLimitConfigError(RuntimeError):
    pass


class DailyLimitReached(RuntimeError):
    """Raised immediately (no waiting) so the router falls back to the next target."""


# ------------------------------------------------------------------------------- buckets
@dataclass
class TokenBucket:
    capacity: float
    refill_per_s: float
    tokens: float = field(init=False)
    updated: float = field(init=False)
    lock: asyncio.Lock = field(init=False, default_factory=asyncio.Lock)

    def __post_init__(self) -> None:
        self.tokens = self.capacity
        self.updated = time.monotonic()

    def _refill(self) -> None:
        now = time.monotonic()
        self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.refill_per_s)
        self.updated = now

    async def take(self, n: float) -> float:
        """Block until n units are available, then consume them. Returns seconds waited.
        A request larger than the whole bucket is clamped to capacity so it can never deadlock."""
        n = min(n, self.capacity)
        waited = 0.0
        async with self.lock:  # one waiter at a time drains the bucket (FIFO-ish)
            while True:
                self._refill()
                if self.tokens >= n:
                    self.tokens -= n
                    return waited
                delay = (n - self.tokens) / self.refill_per_s
                await asyncio.sleep(delay)
                waited += delay

    def adjust(self, delta: float) -> None:
        """Debit (positive) or credit (negative) after the fact; may go negative."""
        self._refill()
        self.tokens = min(self.capacity, self.tokens - delta)


class ModelLimiter:
    def __init__(self, key: Key, limits: ModelLimits) -> None:
        self.key = key
        self.requests = TokenBucket(capacity=limits.rpm, refill_per_s=limits.rpm / 60.0)
        self.tokens = TokenBucket(capacity=limits.tpm, refill_per_s=limits.tpm / 60.0) if limits.tpm else None
        self.rpd = limits.rpd
        self._day = _utc_day()
        self._day_count = 0

    def _check_daily(self) -> None:
        if self.rpd is None:
            return
        if (today := _utc_day()) != self._day:
            self._day, self._day_count = today, 0
        if self._day_count >= self.rpd:
            raise DailyLimitReached(f"{self.key}: in-memory daily count reached rpd={self.rpd}")

    async def acquire(self, est_tokens: int) -> float:
        self._check_daily()
        waited = await self.requests.take(1)
        if self.tokens is not None:
            waited += await self.tokens.take(est_tokens)
        self._day_count += 1
        return waited

    def settle(self, est_tokens: int, actual_tokens: int | None) -> None:
        if actual_tokens is not None and self.tokens is not None:
            self.tokens.adjust(actual_tokens - est_tokens)


def _utc_day() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


# ---------------------------------------------------------------------- daily-429 parsing
_DAILY_MARKERS = ("per day", "per-day", "perday", "requests per day", "tokens per day", "(rpd)", "(tpd)", "daily")
_DURATION = re.compile(r"(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m(?!s))?(?:(\d+(?:\.\d+)?)s)?$")


def _parse_duration(s: str) -> float | None:
    """'37s', '1h2m3.5s', '120' -> seconds."""
    s = s.strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", s):
        return float(s)
    m = _DURATION.match(s)
    if not m or not any(m.groups()):
        return None
    h, mi, se = (float(g) if g else 0.0 for g in m.groups())
    return h * 3600 + mi * 60 + se


def _next_local_midnight(now: datetime, tz_name: str) -> datetime:
    tz = ZoneInfo(tz_name)
    local = now.astimezone(tz)
    nxt = datetime.combine(local.date() + timedelta(days=1), datetime.min.time(), tzinfo=tz)
    return nxt.astimezone(UTC)


def daily_exhaustion_until(provider: str, headers: dict[str, str], body: str,
                           now: datetime | None = None) -> datetime | None:
    """If a 429 says a DAILY limit is hit, return when to retry that model; otherwise None.

    Reset time, in order:
      1. provider hint: Retry-After header; Groq x-ratelimit-reset-requests (documented as the
         requests-per-day reset); Gemini RetryInfo.retryDelay in the error body;
      2. the provider's documented daily reset (config llm_daily_reset_tz; Gemini = midnight Pacific);
      3. none known (Groq without hints): return None -> caller fails over but persists nothing.
    """
    now = now or datetime.now(UTC)
    if not any(m in body.lower() for m in _DAILY_MARKERS):
        return None
    h = {k.lower(): v for k, v in headers.items()}
    hint: float | None = None
    for name in ("retry-after", "x-ratelimit-reset-requests"):
        if name in h and (hint := _parse_duration(h[name])) is not None:
            break
    if hint is None:
        try:
            for d in json.loads(body).get("error", {}).get("details", []):
                if "retryDelay" in d:
                    hint = _parse_duration(d["retryDelay"])
                    break
        except (ValueError, AttributeError):
            pass
    if hint is not None:
        return now + timedelta(seconds=hint)
    if provider == "openrouter" and h.get("x-ratelimit-reset", "").isdigit():
        # OpenRouter: X-RateLimit-Reset = epoch milliseconds of the free-tier daily reset
        until = datetime.fromtimestamp(int(h["x-ratelimit-reset"]) / 1000, tz=UTC)
        if until > now:
            return until
    tz_name = get_settings().llm_daily_reset_tz.get(provider)
    if tz_name:
        return _next_local_midnight(now, tz_name)
    log.warning("%s: daily 429 without a reset hint and no documented reset time; not persisting", provider)
    return None


# ------------------------------------------------------------------------ persistence
class QuotaStore(Protocol):
    async def load_active(self) -> dict[Key, datetime]: ...
    async def mark(self, provider: str, model: str, until: datetime, reason: str) -> None: ...


def key_tag(provider: str) -> str:
    """Short, non-reversible id of the provider API key in use (8 hex chars of SHA-256; never the key itself).
    Quota state is stored per key, so swapping a key starts with a clean slate automatically."""
    key = getattr(get_settings(), f"{provider}_api_key", "") or ""
    return hashlib.sha256(key.encode()).hexdigest()[:8] if key else "nokey"


def tagged_model(provider: str, model: str) -> str:
    return f"{model}@{key_tag(provider)}"


def untag_model(provider: str, stored: str) -> str | None:
    """The model name if `stored` belongs to the CURRENT key, else None (other key, or a row from before tagging)."""
    model, sep, tag = stored.rpartition("@")
    return model if sep and tag == key_tag(provider) else None


class SupabaseQuotaStore:
    """Backed by the `llm_quota_state` table (service role only). The model column holds "<model>@<key tag>"."""

    async def load_active(self) -> dict[Key, datetime]:
        from app.core.supabase import get_service_client

        db = await get_service_client()
        now = datetime.now(UTC).isoformat()
        res = await db.table("llm_quota_state").select("*").gt("exhausted_until", now).execute()
        out: dict[Key, datetime] = {}
        for r in res.data:
            if (model := untag_model(r["provider"], r["model"])) is not None:
                out[(r["provider"], model)] = datetime.fromisoformat(r["exhausted_until"])
        return out

    async def mark(self, provider: str, model: str, until: datetime, reason: str) -> None:
        from app.core.supabase import get_service_client

        db = await get_service_client()
        await db.table("llm_quota_state").upsert(
            {"provider": provider, "model": tagged_model(provider, model), "exhausted_until": until.isoformat(),
             "reason": reason[:500], "updated_at": datetime.now(UTC).isoformat()},
            on_conflict="provider,model",
        ).execute()


# --------------------------------------------------------------------------- registry
class LimiterRegistry:
    def __init__(self, store: QuotaStore) -> None:
        self.store = store
        self._limiters: dict[Key, ModelLimiter] = {}
        self._exhausted: dict[Key, datetime] = {}

    async def load_persisted(self) -> None:
        """Call once at startup so models exhausted before a restart stay skipped."""
        self._exhausted.update(await self.store.load_active())

    def limiter(self, provider: str, model: str) -> ModelLimiter:
        key = (provider, model)
        if key not in self._limiters:
            limits = model_limits(provider, model)
            if limits is None:  # noqa: SIM102
                raise RateLimitConfigError(
                    f"no limits for {provider}:{model} in {provider.upper()}_LIMITS "
                    "(use the real limits reported by scripts/verify_apis.py)"
                )
            self._limiters[key] = ModelLimiter(key, limits)
        return self._limiters[key]

    def exhausted_until(self, provider: str, model: str) -> datetime | None:
        until = self._exhausted.get((provider, model))
        if until and until <= datetime.now(UTC):
            del self._exhausted[(provider, model)]
            return None
        return until

    async def acquire(self, provider: str, model: str, est_tokens: int) -> float:
        if until := self.exhausted_until(provider, model):
            raise DailyLimitReached(f"{provider}:{model} exhausted until {until.isoformat()}")
        if provider == "openrouter":  # the free daily limit is shared by every :free model on the account
            from app.core.config import get_settings
            today = _utc_day()
            used = sum(lim._day_count for (p, _m), lim in self._limiters.items() if p == "openrouter" and lim._day == today)
            if used >= get_settings().openrouter_account_rpd:
                raise DailyLimitReached(f"openrouter: account-wide free limit reached ({used} requests today)")
        return await self.limiter(provider, model).acquire(est_tokens)

    def settle(self, provider: str, model: str, est_tokens: int, actual_tokens: int | None) -> None:
        self.limiter(provider, model).settle(est_tokens, actual_tokens)

    async def on_429(self, provider: str, model: str, headers: dict[str, str], body: str) -> bool:
        """Record a 429. Returns True if it was a DAILY limit (model now marked exhausted)."""
        until = daily_exhaustion_until(provider, headers, body)
        if until is None:
            return False
        self._exhausted[(provider, model)] = until
        if provider == "openrouter":  # account-wide: every :free model is out until the same time
            from app.core.config import get_settings
            for t in get_settings().llm_emergency_targets:
                p, m = t.split(":", 1)
                if p == "openrouter":
                    self._exhausted[(p, m)] = until
        try:
            await self.store.mark(provider, model, until, body)
        except Exception:  # persistence failure must not break the audit; memory flag still holds
            log.exception("could not persist exhaustion for %s:%s", provider, model)
        return True


def estimate_tokens(text: str, max_output_tokens: int) -> int:
    """Rough pre-call estimate (~4 chars/token) used only for queueing; corrected by settle()."""
    return len(text) // 4 + max_output_tokens
