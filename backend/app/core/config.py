"""Runtime configuration, loaded from environment variables / the repo-root .env.

Per project rule 8, config holds ONLY: API keys, model IDs, score weights,
Scrapingdog credit prices, concurrency/time limits, plan limits.
"""
import json
import logging
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, Field, ValidationError, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

log = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]

PROVIDERS = ("groq", "gemini", "openrouter")


class ModelLimits(BaseModel):
    rpm: int = Field(gt=0)
    tpm: int | None = Field(default=None, gt=0)  # None = provider publishes no token limit
    rpd: int | None = Field(default=None, gt=0)


# Built-in free-tier limits as measured with scripts/verify_apis.py (2026-11-30). GROQ_LIMITS / GEMINI_LIMITS /
# OPENROUTER_LIMITS are optional: entries given there override these per model; a bad value falls back to these.
DEFAULT_LIMITS: dict[str, dict[str, dict[str, int | None]]] = {
    "groq": {
        "openai/gpt-oss-120b": {"rpm": 30, "tpm": 8000, "rpd": 1000},
        "openai/gpt-oss-20b": {"rpm": 30, "tpm": 8000, "rpd": 1000},
        "qwen/qwen3.8-27b": {"rpm": 30, "tpm": 8000, "rpd": 1000},
    },
    "gemini": {
        "gemini-3.8-flash": {"rpm": 5, "tpm": 250000, "rpd": 20},
        "gemini-3.6-flash": {"rpm": 5, "tpm": 250000, "rpd": 20},
        "gemini-4-hydrogen": {"rpm": 5, "tpm": 250000, "rpd": 20},
        "gemini-3.5-flash-lite": {"rpm": 15, "tpm": 250000, "rpd": 500},
        "gemini-3.1-flash-lite": {"rpm": 15, "tpm": 250000, "rpd": 500},
        "gemma-4-31b-it": {"rpm": 30, "tpm": 16000, "rpd": 14400},
    },
    "openrouter": {
        "nvidia/nemotron-3-ultra-550b-a55b:free": {"rpm": 20, "tpm": None, "rpd": 50},
        "nvidia/nemotron-3.5-super-vl:free": {"rpm": 20, "tpm": None, "rpd": 50},
    },
}


def _default_limits(provider: str) -> dict[str, ModelLimits]:
    return {m: ModelLimits(**v) for m, v in DEFAULT_LIMITS[provider].items()}


def parse_limits(provider: str, raw: Any) -> dict[str, ModelLimits]:
    """Defaults merged with the env value. Tolerates surrounding quotes/whitespace; a bad value logs one warning
    naming the field (never the value) and returns the defaults instead of crashing startup."""
    field = f"{provider.upper()}_LIMITS"
    out = _default_limits(provider)
    if raw is None:
        return out
    try:
        if isinstance(raw, str):
            text = raw.strip()
            while len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
                text = text[1:-1].strip()
            if not text:
                return out
            raw = json.loads(text)
        if not isinstance(raw, dict):
            raise ValueError("not a JSON object")
        out.update({str(m): v if isinstance(v, ModelLimits) else ModelLimits.model_validate(v) for m, v in raw.items()})
        return out
    except (ValueError, TypeError, ValidationError):
        log.warning("%s is not valid JSON of {model: {rpm, tpm, rpd}}; using the built-in defaults", field)
        return _default_limits(provider)


# Every free model, in the order the claim verifier and the mention check try them (OpenRouter :free appended by
# route_targets).
FULL_FREE_CHAIN = (
    "groq:openai/gpt-oss-120b", "groq:openai/gpt-oss-20b", "groq:qwen/qwen3.8-27b",
    "gemini:gemini-3.1-flash-lite", "gemini:gemma-4-31b-it",
    "gemini:gemini-3.6-flash", "gemini:gemini-3.8-flash", "gemini:gemini-4-hydrogen",
)
# The fixer (listing rewrite) tries Gemini first: on 2026-12-01 all three Groq models failed the structured rewrite
# output and Flash Lite wrote it, so Groq-first only cost time (user decision 2026-12-01).
FIXER_CHAIN = (
    "gemini:gemini-3.1-flash-lite", "gemini:gemini-3.5-flash-lite", "gemini:gemma-4-31b-it",
    "gemini:gemini-3.6-flash", "gemini:gemini-3.8-flash", "gemini:gemini-4-hydrogen",
    "groq:openai/gpt-oss-120b", "groq:openai/gpt-oss-20b", "groq:qwen/qwen3.8-27b",
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,
    )

    # --- secrets ---
    scrapingdog_api_key: str = ""
    groq_api_key: str = ""
    gemini_api_key: str = ""
    openrouter_api_key: str = ""
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_anon_key: str = ""
    resend_api_key: str = ""

    # --- model IDs (context section 6) ---
    groq_model: str = "openai/gpt-oss-120b"
    gemini_model: str = ""  # chosen from verify_apis.py list-models output
    openrouter_model: str = ""  # emergency-only; must end in ":free" (hard guard in providers.py)

    # Per-model reasoning effort (gpt-oss only); fewer reasoning tokens against the 8K TPM limit.
    groq_reasoning_effort: dict[str, str] = Field(
        default_factory=lambda: {"openai/gpt-oss-120b": "low", "openai/gpt-oss-20b": "low"})
    # Models that reject a separate system instruction: the system text is merged into the first user turn.
    llm_no_system_instruction_prefixes: list[str] = Field(default_factory=lambda: ["gemma-"])

    # --- provider base URLs ---
    groq_base_url: str = "https://api.groq.com/openai/v1"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    scrapingdog_base_url: str = "https://api.scrapingdog.com"

    # --- Scrapingdog credit prices (context section 5) ---
    scrapingdog_credits: dict[str, int] = Field(
        default_factory=lambda: {
            "amazon_product": 1,
            "amazon_search": 1,
            "google_shopping": 10,
            "google_ai_mode": 10,
            "chatgpt": 10,
            # Scrape calls are measured (usage check before/after, ScrapingdogClient.call). These are only the
            # fallbacks when the usage check fails: Amazon pages cost 10 even with dynamic=false (a PDF cost 1).
            "scrape": 10,
            "scrape_dynamic": 10,
        }
    )

    # Amazon listing guidelines (Fix step RAG). Public, official Amazon pages only; fetched via Scrapingdog.
    # Probed 2026-12-01: these two returned rule text without a login. Seller Central help pages returned only the
    # site shell; the "Building your detail page" PDF returned binary only. region: IN rules win over US rules.
    guideline_sources: list[dict[str, str]] = Field(default_factory=lambda: [
        {"key": "sell-list", "region": "IN", "url": "https://sell.amazon.in/sell-online/list-your-products?lang=en-IN"},
        {"key": "aa-start", "region": "IN",
         "url": "https://www.aboutamazon.in/md/news/small-business/how-to-start-selling-on-amazon"},
    ])
    guideline_refresh_days: int = 7  # re-ingest a source at most once a week
    guideline_refresh_max_credits: int = 20  # hard cap per weekly refresh (2 sources x 10)
    guideline_top_k: int = 5

    # --- frontend origins allowed by CORS (local dev + deployed URL) ---
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    # --- limits ---
    scrapingdog_concurrency: int = 5
    scrapingdog_timeout_s: float = 60.0
    scrapingdog_max_retries: int = 2
    api_cache_ttl_hours: int = 24
    llm_timeout_s: float = 60.0

    # --- LLM routing (context section 6): job -> ordered targets. First is primary; on 429 /
    # 5xx / daily exhaustion the wrapper moves to the next. A target is "provider:model-id"
    # (or bare "provider" = that provider's default model from GROQ_MODEL / GEMINI_MODEL).
    # Chains: Flash Lite <-> Gemma <-> Groq; full-Flash jobs fall back to Flash Lite.
    llm_routes: dict[str, list[str]] = Field(
        default_factory=lambda: {
            # Fallback order (user decision): Gemma 4 31B (14.4K RPD) first, then Flash Lite, then Groq; the
            # emergency OpenRouter :free target is appended last to every route.
            **{f"buyer_agent_{i}": ["gemini:gemini-3.5-flash-lite", "gemini:gemini-3.1-flash-lite",
                                    "gemini:gemma-4-31b-it", "groq:openai/gpt-oss-120b"] for i in (1, 2)},
            "buyer_agent_3": ["gemini:gemini-3.5-flash-lite", "gemini:gemma-4-31b-it",
                              "gemini:gemini-3.1-flash-lite", "groq:openai/gpt-oss-120b"],
            "buyer_agent_4": ["gemini:gemini-3.1-flash-lite", "gemini:gemma-4-31b-it",
                              "gemini:gemini-3.5-flash-lite", "groq:openai/gpt-oss-120b"],
            **{f"buyer_agent_{i}": ["gemini:gemini-3.1-flash-lite", "gemini:gemma-4-31b-it",
                                    "gemini:gemini-3.5-flash-lite", "groq:openai/gpt-oss-120b"] for i in (5, 6)},
            "buyer_agent_7": ["groq:openai/gpt-oss-120b", "gemini:gemma-4-31b-it",
                              "gemini:gemini-3.1-flash-lite", "gemini:gemini-3.5-flash-lite"],
            "buyer_agent_8": ["groq:qwen/qwen3.8-27b", "gemini:gemma-4-31b-it",
                              "gemini:gemini-3.1-flash-lite", "gemini:gemini-3.5-flash-lite"],
            "category": ["gemini:gemini-3.5-flash-lite", "gemini:gemini-3.1-flash-lite",
                         "gemini:gemma-4-31b-it", "groq:openai/gpt-oss-120b"],
            "persona": ["gemini:gemini-3.6-flash", "gemini:gemma-4-31b-it", "gemini:gemini-3.1-flash-lite",
                        "gemini:gemini-3.5-flash-lite", "groq:openai/gpt-oss-120b"],
            "verdict": ["gemini:gemini-3.8-flash", "gemini:gemini-3.5-flash-lite",
                        "gemini:gemini-3.1-flash-lite", "gemini:gemma-4-31b-it"],
            # Fix step + mention check: every free model (fixer Gemini first, the others Groq first); the two
            # OpenRouter :free targets are appended last. Premium Flash models stay here even in DEV_MODE.
            "fixer": list(FIXER_CHAIN),
            **{job: list(FULL_FREE_CHAIN) for job in ("claim_verifier", "mention_check")},
        }
    )

    # Emergency-only last fallback appended to EVERY route (free model; hard ':free' guard in providers.py).
    # Emergency-only OpenRouter :free models, tried in order after every other model in a route. No Qwen or
    # DeepSeek :free model was listed by OpenRouter on 2026-11-30, so the second one is another NVIDIA model.
    llm_emergency_targets: list[str] = Field(default_factory=lambda: [
        "openrouter:nvidia/nemotron-3-ultra-550b-a55b:free",
        "openrouter:nvidia/nemotron-3.5-super-vl:free",
    ])
    # OpenRouter's free daily request limit is per ACCOUNT, shared by every :free model.
    openrouter_account_rpd: int = 50
    # When every model in a route fails only briefly (503, per-minute 429, timeout), walk the chain again
    # after these waits. Models out for the day are skipped; waiting is not charged to agent budgets.
    llm_retry_waits_s: list[float] = Field(default_factory=lambda: [15.0, 45.0, 90.0])
    # Full-Flash models with a tiny free daily quota (20 RPD). DEV_MODE strips them from every
    # route so testing never burns that quota; the remaining chain (Flash Lite/Gemma/Groq) is used.
    llm_premium_targets: list[str] = Field(
        default_factory=lambda: ["gemini:gemini-3.6-flash", "gemini:gemini-3.8-flash", "gemini:gemini-4-hydrogen"]
    )
    dev_mode: bool = True  # DEV_MODE in .env; set false for the demo
    # Routes that keep the premium Flash models even in DEV_MODE (as late fallbacks): a fix must not fail while
    # any free model is still available.
    llm_premium_kept_routes: list[str] = Field(default_factory=lambda: ["fixer", "claim_verifier", "mention_check"])

    # --- LLM rate limits, PER MODEL (both providers limit per model). JSON maps in .env:
    #   GROQ_LIMITS={"<model-id>": {"rpm": .., "tpm": .., "rpd": ..}}
    # No defaults: set from the real limits verify_apis.py reports. A model without an entry
    # cannot be called (the limiter refuses).
    # Optional (built-in defaults in DEFAULT_LIMITS). NoDecode: parsed by parse_limits, never by the env source,
    # so a quoted or malformed value can no longer crash startup.
    groq_limits: Annotated[dict[str, ModelLimits], NoDecode] = Field(default_factory=lambda: _default_limits("groq"))
    gemini_limits: Annotated[dict[str, ModelLimits], NoDecode] = Field(default_factory=lambda: _default_limits("gemini"))
    # OpenRouter limits are per key; keyed by model id for the limiter. Values from verify_apis.py (/key + headers).
    openrouter_limits: Annotated[dict[str, ModelLimits], NoDecode] = Field(
        default_factory=lambda: _default_limits("openrouter"))

    @field_validator("groq_limits", "gemini_limits", "openrouter_limits", mode="before")
    @classmethod
    def _limits(cls, v: Any, info) -> dict[str, ModelLimits]:
        return parse_limits(info.field_name.removesuffix("_limits"), v)
    # Emergency-only OpenRouter models must be ":free" AND from these families.
    openrouter_allowed_families: list[str] = Field(default_factory=lambda: ["qwen", "deepseek", "nvidia"])

    # Fallback daily-quota reset (time zone whose midnight resets the daily quota), used only when
    # a daily 429 carries no reset hint. Gemini docs: "RPD quotas reset at midnight Pacific time."
    # Groq docs state no reset time, so Groq has no entry: without a hint nothing is persisted.
    llm_daily_reset_tz: dict[str, str] = Field(default_factory=lambda: {"gemini": "America/Los_Angeles"})

    # --- Buyer agents (Phase 1): code runs data steps, LLM makes exactly 2 calls per agent
    agent_shortlist_max: int = 5
    agent_query_max_words: int = 8
    rerun_votes: int = 3  # each re-run decision is asked this many times; majority decides
    # Within one fix run, a model that answers 503 or 429 is skipped by the re-run calls for this long (as long as
    # another model in the route is still available).
    rerun_cooldown_s: float = 60.0
    claim_min_coverage: float = 0.8  # share of a claim's content words that must be in its source quote
    # mention detection (product-level): ASIN/link, or brand + distinctive model words in one sentence.
    # share of distinctive model words present next to the brand:
    mention_fuzzy_high: float = 0.5  # >= high: product mentioned (brand_model)
    mention_fuzzy_low: float = 0.25  # (0, high): ambiguous -> one LLM confirmation; 0 -> brand only
    # Real-AI: how many persona queries to ask (2 train + 2 held-out by default; 8 for the demo)
    real_ai_queries: int = 4
    # Evidence rows count as "seller behind" (citable by the verdict) only past these gaps
    gap_price_pct: float = 5.0  # seller price > median of opened candidates by more than this %
    gap_rating: float = 0.2  # seller rating lower than the winners' average by at least this
    gap_reviews_share: float = 0.5  # seller reviews < this share of the winners' median
    gap_spec_min_share: float = 0.5  # a spec is "missing" only if at least this share of the winners state it
    gap_majority_share: float = 0.5  # discovery/title/images/A+/badges/ads: seller lacks what > this share of winners have
    # a seller-name token is "generic" (not distinctive) if it appears in >= this share of the live
    # Amazon category-search titles
    mention_generic_share: float = 0.2
    market_band_low: float = 0.3  # Google Shopping offers kept only within 0.3x-3x of the Amazon search median
    market_band_high: float = 3.0
    agent_inspect_max: int = 3  # Amazon Product fetched only for the top N ranked shortlisted ASINs
    agent_temperature: float = 0.3
    agent_timeout_s: float = 240.0  # per-agent LLM time only (slow free fallbacks need room); Scrapingdog wait/request time is not counted

    # --- Plan limits / usage (Phase 4) ---
    free_audits_per_month: int = 5  # manual audits per user per calendar month on the free plan
    usage_exempt_emails: list[str] = Field(default_factory=lambda: ["cherry-eval@example.com"])

    # --- Watchdog + alerts (Phase 4) ---
    watchdog_check_interval_min: int = 15  # scheduler tick; due jobs run on the tick
    watchdog_daily_interval_h: int = 24
    watchdog_weekly_interval_d: int = 7
    alert_score_points: float = 10.0  # alert when the Cherry Score moves by at least this much
    resend_base_url: str = "https://api.resend.com"
    resend_from: str = "Cherry <onboarding@resend.dev>"
    # Shared secret for POST /internal/watchdog (GitHub Actions cron). Empty = endpoint disabled.
    watchdog_token: str = ""
    # Recipient of the ONE test alert in scripts/check_phase4.py (must be the Resend account's own address).
    alert_test_email: str = ""

    # --- Cherry Score weights (context section 9) ---
    weight_discovery: float = 0.15
    weight_shortlist: float = 0.25
    weight_pick: float = 0.40
    weight_real_ai: float = 0.20

    def secret_values(self) -> list[str]:
        """Every secret currently loaded; used to scrub logs and stored params."""
        vals = [
            self.scrapingdog_api_key,
            self.groq_api_key,
            self.gemini_api_key,
            self.openrouter_api_key,
            self.supabase_service_role_key,
            self.resend_api_key,
            self.watchdog_token,
        ]
        return [v for v in vals if v]


@lru_cache
def get_settings() -> Settings:
    return Settings()


def route_for_buyer_agent(agent_index: int) -> str:
    """agent_index is 1-based (1..8)."""
    return f"buyer_agent_{agent_index}"


def route_targets(job: str) -> list[tuple[str, str]]:
    """Ordered (provider, model) targets for a job, with premium models removed in DEV_MODE."""
    s = get_settings()
    if job not in s.llm_routes:
        raise KeyError(f"no LLM route configured for job {job!r}")
    targets = list(s.llm_routes[job])
    for t in s.llm_emergency_targets:
        if t not in targets:
            targets.append(t)
    if s.dev_mode and job not in s.llm_premium_kept_routes:
        targets = [t for t in targets if t not in s.llm_premium_targets]
    if not targets:
        raise ValueError(f"route {job!r} has no targets left (DEV_MODE={s.dev_mode})")
    return [resolve_target(t) for t in targets]


def resolve_target(target: str) -> tuple[str, str]:
    """'groq' -> ('groq', GROQ_MODEL); 'groq:some-model' -> ('groq', 'some-model')."""
    s = get_settings()
    provider, _, model = target.partition(":")
    if provider not in PROVIDERS:
        raise ValueError(f"unknown LLM provider in route target {target!r}")
    model = model or getattr(s, f"{provider}_model")
    if not model:
        raise ValueError(f"{provider.upper()}_MODEL is not set (route target {target!r})")
    return provider, model


def model_limits(provider: str, model: str) -> ModelLimits | None:
    return getattr(get_settings(), f"{provider}_limits").get(model)
