"""LLM free-tier quota today, per model in use: requests left from the configured RPD minus requests sent since
the provider's daily reset (llm_calls), and the persisted daily exhaustion from llm_quota_state."""
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends

from app.core.auth import CurrentUser, current_user
from app.llm.ratelimit import untag_model
from app.core.config import get_settings, model_limits, route_targets
from app.core.supabase import get_service_client
from app.schemas.api import ModelQuota, QuotaOut

router = APIRouter(tags=["quota"])


def _window_start(provider: str, now: datetime) -> datetime:
    tz = get_settings().llm_daily_reset_tz.get(provider)
    if tz:  # documented daily reset (Gemini: midnight Pacific)
        local = now.astimezone(ZoneInfo(tz))
        return datetime.combine(local.date(), datetime.min.time(), tzinfo=ZoneInfo(tz)).astimezone(UTC)
    return now - timedelta(hours=24)  # no documented reset: rolling 24 h


@router.get("/llm-quota", response_model=QuotaOut)
async def llm_quota(user: CurrentUser = Depends(current_user)) -> QuotaOut:
    s = get_settings()
    db = await get_service_client()
    now = datetime.now(UTC)
    targets: list[tuple[str, str]] = []
    for job in s.llm_routes:
        for t in route_targets(job):
            if t not in targets:
                targets.append(t)
    state = {}  # only rows of the API keys in use now ("<model>@<key tag>")
    for r in (await db.table("llm_quota_state").select("provider,model,exhausted_until").execute()).data:
        if (m := untag_model(r["provider"], r["model"])) is not None:
            state[(r["provider"], m)] = r["exhausted_until"]
    out = []
    for provider, model in targets:
        lim = model_limits(provider, model)
        rpd = lim.rpd if lim else None
        q = db.table("llm_calls").select("id", count="exact").eq("provider", provider)
        if provider == "openrouter":  # one free daily budget for the whole account, shared by every :free model
            rpd = s.openrouter_account_rpd
        else:
            q = q.eq("model", model)
        res = await q.gte("created_at", _window_start(provider, now).isoformat()).neq("status", "http_429").limit(1).execute()
        used = res.count or 0
        until = state.get((provider, model))
        until_dt = datetime.fromisoformat(until) if until else None
        if until_dt and until_dt <= now:
            until_dt = None
        left = 0 if until_dt else (max(rpd - used, 0) if rpd is not None else None)
        out.append(ModelQuota(provider=provider, model=model, rpd=rpd, used_today=used, left=left, exhausted_until=until_dt))
    return QuotaOut(models=out, as_of=now)
