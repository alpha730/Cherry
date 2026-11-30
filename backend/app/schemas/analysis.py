"""Phase 2 contracts: Real-AI checks, evidence table, verdict, score."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Engine = Literal["chatgpt", "ai_mode"]
FixableBy = Literal["listing", "business", "ads"]
MatchMethod = Literal["exact", "brand_model", "llm", "none"]


class AIReference(BaseModel):
    title: str | None = None
    link: str | None = None
    source: str | None = None


class RealAICheck(BaseModel):
    """AI Mode answer text = `markdown` (fallback: text_blocks[].snippet); links from references[],
    text_blocks[].citation_links/links, inline_product. ChatGPT: conversation[] assistant content blocks."""
    persona_id: str
    engine: Engine
    query: str
    mentioned: bool  # the seller's PRODUCT is named (counts in R)
    brand_mentioned: bool = False  # the brand appears but not this product (shown, NOT counted in R)
    match_method: MatchMethod
    matched_text: str | None = None
    fuzzy_score: float | None = None
    answer: str
    references: list[AIReference] = Field(default_factory=list)
    api_call_id: int | None = None


class EngineStatus(BaseModel):
    engine: Engine
    available: bool
    answered: int
    error: str | None = None


class EvidenceRow(BaseModel):
    """One computed signal (pure code over stored API data). `numbers` are the only numbers a verdict
    reason may cite; `trail` keys resolve to the Scrapingdog calls behind the values."""
    key: str
    signal: str
    seller_value: str
    competitor_value: str
    numbers: list[int | float]
    agents: list[str] = Field(default_factory=list)
    fixable_by: FixableBy
    seller_behind: bool = False  # past the minimum gap in config; only these rows may be cited
    trail: list[str] = Field(default_factory=list)


class Evidence(BaseModel):
    label: str
    value: str
    source: str  # EvidenceRow.key


class Reason(BaseModel):
    reason: str
    agents_affected: list[str]
    evidence: list[Evidence]
    fixable_by: FixableBy
    confidence: float


class DroppedReason(BaseModel):
    reason: str
    why: str


class Verdict(BaseModel):
    evidence_table: list[EvidenceRow] = Field(default_factory=list)
    reasons: list[Reason] = Field(default_factory=list)
    dropped_reasons: list[DroppedReason] = Field(default_factory=list)
    summary: str | None = None  # e.g. the "no clear listing weakness" message
    error: str | None = None  # set when the verdict LLM failed (shown honestly)


class ScoreRates(BaseModel):
    discovery: float
    shortlist: float
    pick: float
    real_ai: float
    cherry_score: float
    projected: bool = False
    n_agents: int  # agents that completed (failed agents are excluded)
    discovered_n: int
    shortlisted_n: int
    picked_n: int
    real_ai_mentions: int
    real_ai_answers: int  # answers actually received (denominator of R)
    real_ai_brand_only: int = 0  # brand appeared but not the product (not counted in R)
    weights: dict[str, float] = Field(default_factory=dict)


class QueryOutcome(BaseModel):
    persona_id: str
    query: str
    outcome: Literal["won", "lost", "not_found", "failed"]
    pick_asin: str | None = None
    organic_position: int | None = None
    head_to_head_pick: str | None = None


class PickProduct(BaseModel):
    asin: str
    title: str
    price: int | None = None
    rating: float | None = None
    review_count: int | None = None
    image: str | None = None
    amazons_choice: bool = False
    has_aplus: bool = False
    image_count: int = 0
    picked_by: list[str] = Field(default_factory=list)


class ListingFix(BaseModel):
    title: str
    bullets: list[str]
    attributes: dict[str, str]
    search_terms: list[str]
    advice: list[str]
    removed_claims: list[str]
    questions_for_seller: list[str]


# ---------------- LLM output contracts (strict) ----------------
class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VerdictReasonLLM(_Strict):
    reason: str
    agents_affected: list[str]
    evidence_keys: list[str]
    fixable_by: FixableBy
    confidence: float


class VerdictOutput(_Strict):
    reasons: list[VerdictReasonLLM]


class MentionOutput(_Strict):
    mentioned: bool
    quote: str
