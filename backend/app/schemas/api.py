from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.agent import AgentResult, AgentStep, Persona
from app.schemas.analysis import EngineStatus, PickProduct, QueryOutcome, RealAICheck, ScoreRates, Verdict
from app.schemas.product import ListingChecks, ProductSnapshot


class HealthScrapingdog(BaseModel):
    asin: str
    title: str
    cached: bool
    credits: int
    latency_ms: int


class TrackedProductCreate(BaseModel):
    link: str
    target_buyer: str | None = None
    price_min: int | None = Field(default=None, ge=0)
    price_max: int | None = Field(default=None, ge=0)
    usp: str | None = Field(default=None, max_length=2000)
    competitor_links: list[str] = Field(default_factory=list, max_length=3)
    query_language: Literal["english", "hinglish", "mixed"] = "mixed"


class TrackedProductOut(BaseModel):
    id: str
    asin: str
    created_at: datetime
    target_buyer: str | None = None
    price_min: int | None = None
    price_max: int | None = None
    usp: str | None = None
    competitor_links: list[str] = Field(default_factory=list)
    query_language: str
    snapshot: ProductSnapshot
    checks: ListingChecks


class AuditCreate(BaseModel):
    tracked_product_id: str


class AuditOut(BaseModel):
    id: str
    tracked_product_id: str
    asin: str | None = None
    title: str | None = None
    main_image: str | None = None
    status: Literal["running", "done", "failed"]
    created_at: datetime
    finished_at: datetime | None = None
    credits_used: int = 0
    error: str | None = None


class AgentRunOut(BaseModel):
    persona_id: str
    status: Literal["running", "done", "failed"]
    steps: list[AgentStep] = Field(default_factory=list)
    result: AgentResult | None = None
    error: str | None = None


class AuditDetail(BaseModel):
    audit: AuditOut
    snapshot: ProductSnapshot | None = None
    checks: ListingChecks | None = None
    personas: list[Persona] = Field(default_factory=list)
    runs: list[AgentRunOut] = Field(default_factory=list)


class AuditResults(BaseModel):
    audit: AuditOut
    snapshot: ProductSnapshot | None = None
    checks: ListingChecks | None = None
    score: ScoreRates | None = None
    verdict: Verdict | None = None
    per_query: list[QueryOutcome] = Field(default_factory=list)
    engines: list[EngineStatus] = Field(default_factory=list)
    picks: list[PickProduct] = Field(default_factory=list)
    personas: list[Persona] = Field(default_factory=list)
    runs: list[AgentRunOut] = Field(default_factory=list)


class RealAIOut(BaseModel):
    engines: list[EngineStatus] = Field(default_factory=list)
    checks: list[RealAICheck] = Field(default_factory=list)
    personas: list[Persona] = Field(default_factory=list)
    seller_title: str | None = None
    seller_brand: str | None = None


class TrailCall(BaseModel):
    id: int
    api: str
    endpoint: str
    params: dict
    credits: int
    cached: bool
    latency_ms: int | None = None
    status: int | None = None
    called_at: datetime
    data_fetched_at: datetime | None = None  # when the (cached) response was originally fetched


class TrailOut(BaseModel):
    field: str
    description: str
    calls: list[TrailCall] = Field(default_factory=list)
