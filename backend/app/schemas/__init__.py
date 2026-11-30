from app.schemas.agent import (
    AgentResult,
    AgentStep,
    CandidateReason,
    CategoryOutput,
    DecideOutput,
    HeadToHeadOutput,
    Persona,
    PersonaDraft,
    PersonaSetOutput,
    ShortlistItem,
    ShortlistOutput,
)
from app.schemas.analysis import Evidence, FixAccept, FixResult, ListingFix, RealAICheck, Reason, ScoreRates, Verdict
from app.schemas.api import (
    AgentRunOut,
    AuditDetail,
    AuditResults,
    RealAIOut,
    TrailOut,
    AuditCreate,
    AuditOut,
    HealthScrapingdog,
    TrackedProductCreate,
    TrackedProductOut,
)
from app.schemas.product import (
    Badges,
    CompactRecord,
    CustomerReview,
    ListingChecks,
    MarketContext,
    ProductSnapshot,
    RatingBucket,
    SearchResult,
    ShoppingResult,
)

# Exported to the frontend as TypeScript (scripts/export_schemas.py).
FRONTEND_MODELS = [
    ProductSnapshot, ListingChecks, SearchResult, ShoppingResult, Persona, AgentStep, AgentResult,
    RealAICheck, Verdict, ScoreRates, ListingFix, TrackedProductCreate, TrackedProductOut,
    AuditCreate, AuditOut, HealthScrapingdog, AgentRunOut, AuditDetail, MarketContext,
    AuditResults, RealAIOut, TrailOut, FixResult, FixAccept,
]
