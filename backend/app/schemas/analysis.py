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
    unit: Literal["searches", "buyers", "winners", "products"] | None = None  # what the row's counts count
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


# ---------------------------------------------------------------- Phase 3: fix + proof
class FixAttribute(BaseModel):
    name: str
    value: str
    source: str  # "product_information:<key>" | "bullets" | "title" | "description" | "usp"


class Claim(BaseModel):
    location: str  # "title" | "bullet:<i>"
    text: str
    source: str  # snapshot field or "usp" or "none"
    quote: str | None = None
    supported: bool


class RemovedClaim(BaseModel):
    location: str
    text: str
    why: str


class AdviceCard(BaseModel):
    key: str  # evidence row key
    title: str
    body: str
    fixable_by: FixableBy


class ListingFix(BaseModel):
    title: str
    bullets: list[str]
    attributes: list[FixAttribute] = Field(default_factory=list)
    search_terms: list[str] = Field(default_factory=list)
    advice: list[AdviceCard] = Field(default_factory=list)
    removed_claims: list[RemovedClaim] = Field(default_factory=list)
    questions_for_seller: list[str] = Field(default_factory=list)
    claims: list[Claim] = Field(default_factory=list)


class FixChange(BaseModel):
    id: str  # "title" | "bullet:<i>" | "attr:<name>" | "search_terms"
    label: str
    before: str | None = None
    after: str
    rule_ids: list[str] = Field(default_factory=list)  # Amazon guideline chunk IDs this change follows (verified in code)
    rule_note: str | None = None  # "no specific rule found" / "guidelines not loaded" when rule_ids is empty
    rule_quote: str | None = None  # the part of the cited chunk about this field (e.g. its "Titles" section)
    provided_by_seller: bool = False  # uses a fact the seller confirmed (Yes) or typed as an answer


class GuidelineRule(BaseModel):
    """One retrieved chunk of a public, official Amazon page (fetched via Scrapingdog)."""
    id: str
    region: Literal["IN", "US"]
    heading: str
    body: str
    source_url: str
    source_title: str | None = None
    fetched_at: str
    us_note: str | None = None  # when a US rule disagrees with the IN rule used


class ParsedRule(BaseModel):
    """A hard rule parsed from guideline text (never hardcoded), e.g. title_max_chars = 200."""
    key: Literal["title_max_chars", "bullet_max_chars", "bullet_max_count", "description_max_chars", "no_all_caps",
                 "banned_words"]
    value: int | bool | list[str]
    region: Literal["IN", "US"]
    chunk_id: str
    evidence: str  # the sentence it was parsed from
    us_note: str | None = None


class RuleFix(BaseModel):
    """A change code made so the rewrite obeys a parsed rule."""
    field: str  # "title" | "bullet:<n>"
    rule_id: str
    rule: str
    action: str


class FieldRule(BaseModel):
    """The guideline chunk cited for one listing field, picked by code (None: no chunk mentions the field)."""
    field: Literal["title", "bullets", "description", "search_terms", "attributes"]
    rule_id: str | None = None
    quote: str | None = None


class GuidelinesUsed(BaseModel):
    status: Literal["loaded", "not_loaded"]
    note: str | None = None
    query: str = ""
    rules: list[GuidelineRule] = Field(default_factory=list)  # the top retrieved chunks given to the fixer
    parsed_rules: list[ParsedRule] = Field(default_factory=list)
    rule_fixes: list[RuleFix] = Field(default_factory=list)
    dropped_citations: list[str] = Field(default_factory=list)  # IDs the LLM cited that were not retrieved
    field_rules: list[FieldRule] = Field(default_factory=list)  # per-field retrieval: the chunk each field cites


class RerunDecision(BaseModel):
    persona_id: str
    split: Literal["train", "held_out"]
    mode: Literal["fixed", "control"]  # fixed listing vs original listing, identical setup
    pick_asin: str | None = None
    top3: list[str] = Field(default_factory=list)
    picked_seller: bool = False
    shortlisted_seller: bool = False
    reason: str | None = None
    error: str | None = None
    votes: list[str | None] = Field(default_factory=list)  # pick of each vote (majority -> picked_seller)
    shortlist_votes: int = 0  # votes with the seller in the top 3
    stopped_early: bool = False  # the first votes agreed on the pick and the shortlist, so the rest were not asked


class SearchMatch(BaseModel):
    """A MISSED search (the product was not discovered): its key terms vs the title + search terms.
    Word match only -- not a ranking guarantee."""
    persona_id: str
    split: Literal["train", "held_out"]
    query: str
    key_terms: list[str]
    matched_before: list[str]  # key terms in the current title
    matched_after: list[str]  # key terms in the fixed title + search terms
    matches_before: bool  # all key terms covered
    matches_after: bool


class YesNoQuestion(BaseModel):
    id: str
    claim: str
    question: str
    answer: Literal["yes", "no"] | None = None


class OpenQuestion(BaseModel):
    """A question for the seller, one per attribute (duplicates merged). Answered by typing; never guessed."""
    id: str
    topic: str | None = None  # "Warranty"; None for a free-text question that matched no attribute
    question: str  # "Warranty: period and type?"
    kind: Literal["text", "number"] = "text"
    asked_as: list[str] = Field(default_factory=list)  # the original questions merged into this one
    answer: str | None = None  # exactly what the seller typed
    skipped: bool = False  # "Skip / I don't know": ignored


class SellerAnswer(BaseModel):
    """A typed answer, kept per audit and used by the next fix as a seller-provided fact (like a Yes)."""
    id: str
    topic: str | None = None
    question: str
    value: str


class YesNoAnswers(BaseModel):
    answers: dict[str, Literal["yes", "no"]] = Field(default_factory=dict)  # yes/no on left-out claims
    values: dict[str, str | None] = Field(default_factory=dict)  # open question id -> typed answer ("" / None clears)
    skip: dict[str, bool] = Field(default_factory=dict)  # open question id -> skipped ("I don't know")


class Headline(BaseModel):
    """Fixed vs control under the identical test (the headline). Held-out first."""
    held_out_n: int
    held_out_fixed_picks: int
    held_out_control_picks: int
    all_n: int
    all_fixed_picks: int
    all_control_picks: int
    all_fixed_shortlists: int
    all_control_shortlists: int
    votes_per_buyer: int
    verdict: Literal["fix_better", "no_difference", "fix_worse"]


class SplitRates(BaseModel):
    n: int
    shortlist: float
    pick: float
    shortlisted_n: int
    picked_n: int


class ErrorDetail(BaseModel):
    """What the UI may show about a failure: model name + short status. Full errors stay in the server logs."""
    model: str
    status: str


class FixResult(BaseModel):
    audit_id: str
    status: Literal["running", "done", "failed"]
    error: str | None = None  # user-facing message only (never a raw provider error)
    error_details: list[ErrorDetail] = Field(default_factory=list)
    original_title: str
    original_bullets: list[str]
    fix: ListingFix | None = None
    changes: list[FixChange] = Field(default_factory=list)
    before: ScoreRates | None = None  # live
    after: ScoreRates | None = None  # projected: S, P from re-run with the FIXED listing; D, R live
    control: ScoreRates | None = None  # same re-run setup with the ORIGINAL listing
    held_out_before: SplitRates | None = None  # live, held-out personas only
    held_out_after: SplitRates | None = None  # projected, held-out personas only (headline)
    held_out_control: SplitRates | None = None
    decisions: list[RerunDecision] = Field(default_factory=list)
    headline: Headline | None = None
    search_match: list[SearchMatch] = Field(default_factory=list)  # missed searches only
    guidelines: GuidelinesUsed | None = None  # Amazon rules used by the fixer (None for fixes made before this feature)
    missed_searches: int = 0
    missed_matched_before: int = 0
    missed_matched_after: int = 0
    yes_no: list["YesNoQuestion"] = Field(default_factory=list)
    seller_facts: list[str] = Field(default_factory=list)  # "yes" answers: seller-provided facts (same source as USP)
    open_questions: list["OpenQuestion"] = Field(default_factory=list)  # merged, answerable questions
    seller_answers: list["SellerAnswer"] = Field(default_factory=list)  # typed answers (seller-provided facts)
    accepted_changes: list[str] = Field(default_factory=list)
    accepted_text: str = ""


class FixAccept(BaseModel):
    accepted: list[str]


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


class FixAttributeLLM(_Strict):
    name: str
    value: str
    source: str


class RuleCitationLLM(_Strict):
    change: str  # "title" | "bullet:1".."bullet:5" | "search_terms"
    rule_ids: list[str]  # IDs from amazon_rules; [] when no rule applies


class FixerOutput(_Strict):
    title: str
    bullets: list[str]
    attributes: list[FixAttributeLLM]
    search_terms: list[str]
    questions_for_seller: list[str]
    rule_citations: list[RuleCitationLLM] = Field(default_factory=list)


class ClaimLLM(_Strict):
    location: str
    text: str
    source: str
    quote: str


class VerifierOutput(_Strict):
    claims: list[ClaimLLM]


class MentionOutput(_Strict):
    mentioned: bool
    quote: str
