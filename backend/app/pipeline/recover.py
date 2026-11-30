"""Audits interrupted by a server restart (e.g. `uvicorn --reload`).

The process that ran the audit is gone, so its row stays `running` forever. `recover_audit` marks it failed
honestly and, when some buyer agents had already finished, scores the audit on those agents only (the verdict
and score use the stored agent runs, personas and real-AI rows; no new Scrapingdog calls). The Results page then
shows it as "Partial: X of Y agents".
"""
import asyncio
import logging
from datetime import UTC, datetime

from app.core.supabase import get_service_client
from app.pipeline import events
from app.schemas.agent import AgentResult, CategoryOutput, Persona
from app.schemas.analysis import RealAICheck
from app.schemas.product import ProductSnapshot

log = logging.getLogger(__name__)
_RECOVERING: set[str] = set()
RESTART_MSG = "stopped when the server restarted"


def is_orphaned(audit: dict) -> bool:
    """Running in the DB but not in this process (single worker: then nobody is running it)."""
    ch = events.CHANNELS.get(audit["id"])
    return audit["status"] == "running" and (ch is None or ch.done)


def recover_later(audit_id: str) -> None:
    if audit_id in _RECOVERING:
        return
    _RECOVERING.add(audit_id)
    task = asyncio.get_running_loop().create_task(recover_audit(audit_id))
    task.add_done_callback(lambda _t: _RECOVERING.discard(audit_id))


async def recover_audit(audit_id: str) -> dict:
    db = await get_service_client()
    a = (await db.table("audits").select("*, tracked_products(*)").eq("id", audit_id).execute()).data
    if not a or not is_orphaned(a[0]):
        return {"status": "skipped"}
    a = a[0]
    runs = (await db.table("agent_runs").select("*").eq("audit_id", audit_id).eq("phase", "before").execute()).data
    now = datetime.now(UTC).isoformat()
    for r in runs:
        if r["status"] == "running":
            await db.table("agent_runs").update({"status": "failed", "error": f"Agent {RESTART_MSG}",
                                                 "finished_at": now}).eq("id", r["id"]).execute()
            r["status"] = "failed"
    prow = (await db.table("personas").select("data").eq("audit_id", audit_id).execute()).data
    personas = sorted([Persona.model_validate(p["data"]) for p in prow], key=lambda p: p.persona_id)
    done = [r for r in runs if r["status"] == "done" and r.get("result")]
    total = len(personas) or len(runs)
    calls = (await db.table("api_calls").select("credits").eq("audit_id", audit_id).execute()).data
    credits = sum(c["credits"] or 0 for c in calls)
    msg = f"This audit {RESTART_MSG} with {len(done)} of {total} buyer agents finished."
    if done and a.get("kind", "manual") != "watchdog_daily":
        msg += " Results are scored on the finished agents only."
    await db.table("audits").update({"status": "failed", "error": msg, "credits_used": credits,
                                     "finished_at": now}).eq("id", audit_id).execute()
    log.info("recovered audit %s: %s", audit_id, msg)
    if not done or a.get("kind", "manual") == "watchdog_daily" or not a.get("snapshot") or not a.get("category"):
        return {"status": "failed", "agents_done": len(done), "agents_total": total}
    has_verdict = (await db.table("verdicts").select("audit_id").eq("audit_id", audit_id).execute()).data
    if has_verdict:
        return {"status": "failed", "agents_done": len(done), "agents_total": total, "scored": True}

    # ---- score the finished agents (no Scrapingdog calls; one verdict LLM call)
    from app.pipeline.audit import AuditRun
    snap = ProductSnapshot.model_validate(a["snapshot"])
    category = CategoryOutput.model_validate(a["category"])
    outcomes = [(r["persona_id"], AgentResult.model_validate(r["result"]) if r["status"] == "done" and r.get("result") else None,
                 r.get("steps") or []) for r in runs]
    rai = (await db.table("real_ai_checks").select("*").eq("audit_id", audit_id).execute()).data
    by_query = {p.query: p.persona_id for p in personas}  # real_ai_checks rows store the query, not the persona
    checks = [RealAICheck.model_validate({**{k: v for k, v in c.items() if k in RealAICheck.model_fields},
                                          "persona_id": by_query.get(c["query"], "")}) for c in rai]
    run = AuditRun(audit_id, a["user_id"], a.get("tracked_products") or {})
    try:
        await run._analyse(db, snap, category, personas, outcomes, checks, [])
    except Exception:
        log.exception("partial scoring failed for %s", audit_id)
        return {"status": "failed", "agents_done": len(done), "agents_total": total, "scored": False}
    finally:
        run.sd.credit_listeners.pop(audit_id, None)
        events.CHANNELS.pop(audit_id, None)
    return {"status": "failed", "agents_done": len(done), "agents_total": total, "scored": True}


async def recover_all() -> None:
    """At startup every `running` audit is orphaned (one worker). Recover them one by one in the background."""
    try:
        db = await get_service_client()
        rows = (await db.table("audits").select("id").eq("status", "running").execute()).data
    except Exception:
        log.exception("could not list running audits at startup")
        return
    for r in rows:
        try:
            await recover_audit(r["id"])
        except Exception:
            log.exception("recovery failed for %s", r["id"])
