"""Phase 4 endpoints: watchdog settings + run-now, history, product summaries, usage."""
import asyncio
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException

from app.core.auth import CurrentUser, current_user
from app.core.supabase import get_service_client
from app.jobs.watchdog import WatchdogSkipped, run_daily
from app.pipeline.usage import usage_summary
from app.schemas.api import FixMarker, HistoryOut, HistoryPoint, ProductSummary, UsageOut, WatchOut, WatchSettings

router = APIRouter(tags=["watchdog"])
_TASKS: set[asyncio.Task] = set()


async def _owned_product(db, pid: str, uid: str) -> dict:
    rows = (await db.table("tracked_products").select("*").eq("id", pid).eq("user_id", uid).execute()).data
    if not rows:
        raise HTTPException(404, "Product not found")
    return rows[0]


def _watch_out(pid: str, j: dict | None) -> WatchOut:
    j = j or {}
    return WatchOut(tracked_product_id=pid, enabled=bool(j.get("enabled")), cadence=j.get("cadence") or "daily",
                    alert_email=j.get("alert_email"), daily_credit_cap=j.get("daily_credit_cap") or 120,
                    last_run_at=j.get("last_run_at"), next_run_at=j.get("next_run_at"), last_status=j.get("last_status"))


@router.get("/products/{pid}/watch", response_model=WatchOut)
async def get_watch(pid: str, user: CurrentUser = Depends(current_user)) -> WatchOut:
    db = await get_service_client()
    await _owned_product(db, pid, user.id)
    rows = (await db.table("watch_jobs").select("*").eq("tracked_product_id", pid).execute()).data
    return _watch_out(pid, rows[0] if rows else None)


@router.post("/products/{pid}/watch", response_model=WatchOut)
async def set_watch(pid: str, body: WatchSettings, user: CurrentUser = Depends(current_user)) -> WatchOut:
    db = await get_service_client()
    await _owned_product(db, pid, user.id)
    row = (await db.table("watch_jobs").upsert({
        "user_id": user.id, "tracked_product_id": pid, "enabled": body.enabled, "cadence": body.cadence,
        "schedule": body.cadence, "alert_email": body.alert_email, "daily_credit_cap": body.daily_credit_cap,
    }, on_conflict="tracked_product_id").execute()).data[0]
    return _watch_out(pid, row)


@router.post("/products/{pid}/watch/run-now")
async def watch_run_now(pid: str, user: CurrentUser = Depends(current_user)) -> dict:
    """Runs the daily watchdog check now and waits for it (demo); returns the new history point."""
    db = await get_service_client()
    await _owned_product(db, pid, user.id)
    try:
        return await run_daily(pid)
    except WatchdogSkipped as e:
        raise HTTPException(409, str(e))


@router.get("/products/{pid}/history", response_model=HistoryOut)
async def history(pid: str, user: CurrentUser = Depends(current_user)) -> HistoryOut:
    db = await get_service_client()
    await _owned_product(db, pid, user.id)
    audits = (await db.table("audits").select("id,kind,created_at,credits_used").eq("tracked_product_id", pid)
              .eq("status", "done").order("created_at").execute()).data
    ids = [a["id"] for a in audits]
    scores = {v["audit_id"]: v["score"] for v in (await db.table("verdicts").select("audit_id,score").in_("audit_id", ids or ["-"]).execute()).data
              if v.get("score")}
    points = [HistoryPoint(audit_id=a["id"], kind=a.get("kind") or "manual", created_at=a["created_at"],
                           cherry_score=scores[a["id"]]["cherry_score"], discovery=scores[a["id"]]["discovery"],
                           shortlist=scores[a["id"]]["shortlist"], pick=scores[a["id"]]["pick"],
                           real_ai=scores[a["id"]]["real_ai"], credits_used=a.get("credits_used") or 0)
              for a in audits if a["id"] in scores]
    fixes = (await db.table("fixes").select("audit_id,created_at,data,projected_score").in_("audit_id", ids or ["-"]).execute()).data
    markers = [FixMarker(audit_id=f["audit_id"], created_at=f["created_at"], accepted=len((f["data"] or {}).get("accepted_changes") or []),
                         projected_score=(f.get("projected_score") or {}).get("cherry_score"))
               for f in fixes if (f["data"] or {}).get("accepted_changes")]
    return HistoryOut(tracked_product_id=pid, points=points, fixes=markers)


@router.get("/products-summary", response_model=list[ProductSummary])
async def products_summary(user: CurrentUser = Depends(current_user)) -> list[ProductSummary]:
    db = await get_service_client()
    tps = (await db.table("tracked_products").select("id").eq("user_id", user.id).execute()).data
    out = []
    for tp in tps:
        aud = (await db.table("audits").select("id,status,created_at,finished_at").eq("tracked_product_id", tp["id"])
               .order("created_at", desc=True).limit(10).execute()).data
        done = [a for a in aud if a["status"] == "done"]
        sc = {v["audit_id"]: v["score"]["cherry_score"] for v in
              (await db.table("verdicts").select("audit_id,score").in_("audit_id", [a["id"] for a in done] or ["-"]).execute()).data
              if v.get("score")}
        scored = [a for a in done if a["id"] in sc]
        watch = (await db.table("watch_jobs").select("enabled").eq("tracked_product_id", tp["id"]).execute()).data
        out.append(ProductSummary(
            tracked_product_id=tp["id"], latest_score=sc[scored[0]["id"]] if scored else None,
            previous_score=sc[scored[1]["id"]] if len(scored) > 1 else None,
            last_checked=(aud[0].get("finished_at") or aud[0]["created_at"]) if aud else None,
            last_audit_id=aud[0]["id"] if aud else None, last_audit_status=aud[0]["status"] if aud else None,
            watch_enabled=bool(watch and watch[0]["enabled"])))
    return out


@router.get("/usage", response_model=UsageOut)
async def usage(user: CurrentUser = Depends(current_user)) -> UsageOut:
    db = await get_service_client()
    return UsageOut(**await usage_summary(db, user.id, user.email))
