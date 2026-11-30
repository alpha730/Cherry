from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Split = Literal["train", "held_out"]
QueryStyle = Literal["short_keyword", "natural_sentence", "hinglish"]
StepType = Literal["search", "query_regenerated", "widen", "shortlist", "inspect", "decide", "head_to_head",
                   "model_switch"]
Phase = Literal["before", "after"]


class Persona(BaseModel):
    persona_id: str
    name: str
    age_band: str
    city_tier: str
    budget_inr: int
    priorities: list[str]
    deal_breakers: list[str]
    expertise: str
    query_style: QueryStyle
    query: str
    split: Split


class AgentStep(BaseModel):
    persona_id: str
    step_type: StepType
    message: str  # built from real data (counts, model ids), never a fixed string
    data: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime


class AgentResult(BaseModel):
    persona_id: str
    discovered: bool
    organic_position: int | None = None
    top3: list[str]
    pick_asin: str | None
    per_candidate_reasons: dict[str, str]
    deciding_factor: str
    head_to_head_pick: str | None = None
    phase: Phase = "before"
    models_used: list[str] = Field(default_factory=list)


# ---------- LLM output contracts (strict: every field required, no extras) ----------
class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ShortlistItem(_Strict):
    asin: str
    reason: str


class ShortlistOutput(_Strict):
    shortlist: list[ShortlistItem]  # ranked best-first, <= agent_shortlist_max


class CandidateReason(_Strict):
    asin: str
    reason: str
    quoted_values: list[str]  # exact field values quoted from the compact records


class DecideOutput(_Strict):
    pick_asin: str
    top3: list[str]
    per_candidate_reasons: list[CandidateReason]
    deciding_factor: str


class HeadToHeadOutput(_Strict):
    pick_asin: str
    reason: str
    quoted_values: list[str]


class PersonaDraft(_Strict):
    name: str
    age_band: str
    city_tier: str
    budget_inr: int
    priorities: list[str]
    deal_breakers: list[str]
    expertise: str
    query_style: QueryStyle
    query: str


class PersonaSetOutput(_Strict):
    personas: list[PersonaDraft]


class QueryOutput(_Strict):
    query: str


class CategoryOutput(_Strict):
    category: str
    seed_keywords: list[str]
