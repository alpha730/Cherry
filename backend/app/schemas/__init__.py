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
from app.schemas.analysis import Evidence, FixAccept, FixResult, YesNoAnswers, ListingFix, RealAICheck, Reason, ScoreRates, Verdict
from app.schemas.api import (
    AgentRunOut,
    ModelQuota,
    QuotaOut,
    AuditDetail,
    AuditResults,
    HistoryOut,
    ProductSummary,
    RealAIOut,
    UsageOut,
    WatchOut,
    WatchSettings,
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
    QuotaOut, ModelQuota,
    ProductSnapshot, ListingChecks, SearchResult, ShoppingResult, Persona, AgentStep, AgentResult,
    RealAICheck, Verdict, ScoreRates, ListingFix, TrackedProductCreate, TrackedProductOut,
    AuditCreate, AuditOut, HealthScrapingdog, AgentRunOut, AuditDetail, MarketContext,
    AuditResults, RealAIOut, TrailOut, FixResult, FixAccept, YesNoAnswers,
    HistoryOut, ProductSummary, UsageOut, WatchOut, WatchSettings,
]
