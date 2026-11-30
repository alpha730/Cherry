import asyncio
import time
from datetime import UTC, datetime, timedelta

import pytest

from app.core import config
from app.core.config import ModelLimits
from app.llm.ratelimit import (
    DailyLimitReached,
    LimiterRegistry,
    ModelLimiter,
    RateLimitConfigError,
    TokenBucket,
    daily_exhaustion_until,
)


class InMemoryStore:
    """Test double standing in for the llm_quota_state table."""

    def __init__(self):
        self.rows = {}

    async def load_active(self):
        now = datetime.now(UTC)
        return {k: v for k, v in self.rows.items() if v > now}

    async def mark(self, provider, model, until, reason):
        self.rows[(provider, model)] = until


@pytest.fixture
def limits(monkeypatch):
    s = config.get_settings()
    monkeypatch.setattr(s, "groq_limits", {
        "model-a": ModelLimits(rpm=100, tpm=100_000, rpd=2),
        "model-b": ModelLimits(rpm=100, tpm=100_000, rpd=2),
    })
    monkeypatch.setattr(s, "gemini_limits", {})


async def test_bucket_queues_instead_of_failing():
    b = TokenBucket(capacity=2, refill_per_s=20)
    t0 = time.monotonic()
    await asyncio.gather(*(b.take(1) for _ in range(4)))
    assert time.monotonic() - t0 >= 0.09


async def test_oversized_request_is_clamped_not_deadlocked():
    await asyncio.wait_for(TokenBucket(capacity=10, refill_per_s=1000).take(10_000), timeout=1)


async def test_settle_corrects_token_bucket():
    lim = ModelLimiter(("p", "m"), ModelLimits(rpm=100, tpm=1000))
    await lim.acquire(100)
    before = lim.tokens.tokens
    lim.settle(est_tokens=100, actual_tokens=400)
    assert lim.tokens.tokens <= before - 299


async def test_limits_are_per_model(limits):
    reg = LimiterRegistry(InMemoryStore())
    await reg.acquire("groq", "model-a", 10)
    await reg.acquire("groq", "model-a", 10)
    with pytest.raises(DailyLimitReached):  # in-memory rpd counter for model-a
        await reg.acquire("groq", "model-a", 10)
    await reg.acquire("groq", "model-b", 10)  # same provider, other model: unaffected


async def test_model_without_limits_is_refused(limits):
    with pytest.raises(RateLimitConfigError):
        await LimiterRegistry(InMemoryStore()).acquire("gemini", "anything", 10)


def test_daily_429_detection():
    now = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)
    groq_body = '{"error":{"message":"Rate limit reached for model on requests per day (RPD): Limit 1000"}}'
    assert daily_exhaustion_until("groq", {"retry-after": "120"}, groq_body, now) == now + timedelta(seconds=120)
    # Groq: x-ratelimit-reset-requests is the documented RPD reset
    assert daily_exhaustion_until("groq", {"x-ratelimit-reset-requests": "2m59.5s"}, groq_body, now)         == now + timedelta(seconds=179.5)
    gem_body = ('{"error":{"code":429,"message":"quota","details":[{"violations":[{"quotaId":'
                '"GenerateRequestsPerDayPerProjectPerModel"}]},{"retryDelay":"37s"}]}}')
    assert daily_exhaustion_until("gemini", {}, gem_body, now) == now + timedelta(seconds=37)
    # Gemini, no hint -> next midnight Pacific (PST = UTC-8 on 2026-11-30 -> 2026-12-01 08:00 UTC)
    assert daily_exhaustion_until("gemini", {}, "requests per day exceeded", now) == datetime(2026, 12, 1, 8, tzinfo=UTC)
    # Groq, no hint, no documented reset -> nothing persisted
    assert daily_exhaustion_until("groq", {}, "tokens per day (TPD)", now) is None
    # per-minute 429 is NOT daily
    assert daily_exhaustion_until("groq", {"retry-after": "2"}, "requests per minute (RPM)", now) is None


async def test_daily_429_persists_across_restart(limits):
    store = InMemoryStore()
    reg = LimiterRegistry(store)
    daily = await reg.on_429("groq", "model-a", {"retry-after": "3600"}, "tokens per day (TPD) reached")
    assert daily
    with pytest.raises(DailyLimitReached):
        await reg.acquire("groq", "model-a", 10)

    restarted = LimiterRegistry(store)  # new process, same persisted state
    await restarted.load_persisted()
    with pytest.raises(DailyLimitReached):
        await restarted.acquire("groq", "model-a", 10)
    await restarted.acquire("groq", "model-b", 10)  # only the exhausted model is blocked


async def test_per_minute_429_does_not_mark_exhausted(limits):
    store = InMemoryStore()
    reg = LimiterRegistry(store)
    assert not await reg.on_429("groq", "model-a", {"retry-after": "2"}, "requests per minute (RPM)")
    assert store.rows == {}
    await reg.acquire("groq", "model-a", 10)
