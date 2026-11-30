"""Usage limits: free plan = `free_audits_per_month` manual audits per user per calendar month."""
from datetime import UTC, date, datetime

from fastapi import HTTPException

from app.core.config import get_settings


def month_start(d: date | None = None) -> date:
    d = d or datetime.now(UTC).date()
    return d.replace(day=1)


async def audits_this_month(db, user_id: str) -> int:
    start = month_start().isoformat()
    # failed audits do not count (a server restart or provider outage is not the seller's fault)
    rows = (await db.table("audits").select("id", count="exact").eq("user_id", user_id).eq("kind", "manual")
            .neq("status", "failed").gte("created_at", start).limit(1).execute())
    return rows.count or 0


async def usage_summary(db, user_id: str, email: str | None) -> dict:
    s = get_settings()
    used = await audits_this_month(db, user_id)
    exempt = (email or "").lower() in {e.lower() for e in s.usage_exempt_emails}
    nxt = month_start()
    reset = (nxt.replace(year=nxt.year + 1, month=1) if nxt.month == 12 else nxt.replace(month=nxt.month + 1))
    return {"plan": "free", "audits_used": used, "audits_limit": None if exempt else s.free_audits_per_month,
            "period_start": month_start().isoformat(), "resets_on": reset.isoformat()}


async def enforce_audit_limit(db, user_id: str, email: str | None) -> None:
    """Raise a clear 402 when the monthly free-plan limit is reached (never fail silently)."""
    u = await usage_summary(db, user_id, email)
    if u["audits_limit"] is not None and u["audits_used"] >= u["audits_limit"]:
        raise HTTPException(402, f"Free plan limit reached: {u['audits_used']} of {u['audits_limit']} audits used this "
                                 f"month. Your limit resets on {u['resets_on']}.")


async def record_usage(db, user_id: str, *, audits: int = 0, credits: int = 0, watchdog_runs: int = 0) -> None:
    period = month_start().isoformat()
    row = (await db.table("usage").select("*").eq("user_id", user_id).eq("period", period).execute()).data
    if row:
        r = row[0]
        await db.table("usage").update({"audits": r["audits"] + audits, "credits": r["credits"] + credits,
                                        "watchdog_runs": (r.get("watchdog_runs") or 0) + watchdog_runs}).eq("id", r["id"]).execute()
    else:
        await db.table("usage").insert({"user_id": user_id, "period": period, "audits": audits, "credits": credits,
                                        "watchdog_runs": watchdog_runs}).execute()
