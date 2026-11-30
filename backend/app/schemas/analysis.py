"""Phase 2/3 contracts (defined now as the frontend contract; filled in later phases)."""
from typing import Literal

from pydantic import BaseModel, Field

Engine = Literal["chatgpt", "ai_mode"]
FixableBy = Literal["listing", "price", "reviews", "not_fixable"]


class RealAICheck(BaseModel):
    """Sources: AI Mode -> text_blocks[].snippet / citation_links / inline_product / links,
    references[], shopping_results[], markdown. ChatGPT -> conversation[].content blocks
    (documented shape; live response was empty on 2026-11-30), markdown."""
    engine: Engine
    query: str
    mentioned: bool
    match_method: Literal["exact", "fuzzy", "llm", "none"]
    matched_text: str | None = None
    answer: str


class Evidence(BaseModel):
    label: str
    value: str
    source: str  # api_calls id / field path the value came from


class Reason(BaseModel):
    reason: str
    agents_affected: list[str]
    evidence: list[Evidence]
    fixable_by: FixableBy
    confidence: float


class Verdict(BaseModel):
    evidence_table: list[dict[str, str]] = Field(default_factory=list)
    reasons: list[Reason]
    dropped_reasons: list[str] = Field(default_factory=list)


class ScoreRates(BaseModel):
    discovery: float
    shortlist: float
    pick: float
    real_ai: float
    cherry_score: float
    projected: bool = False


class ListingFix(BaseModel):
    title: str
    bullets: list[str]
    attributes: dict[str, str]
    search_terms: list[str]
    advice: list[str]
    removed_claims: list[str]
    questions_for_seller: list[str]
