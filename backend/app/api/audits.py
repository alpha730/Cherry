from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import StreamingResponse

from app.core.auth import CurrentUser, current_user, current_user_sse
from app.core.supabase import get_service_client
from app.pipeline import events
from app.pipeline.audit import start_audit
from app.schemas.agent import Persona
from app.schemas.analysis import EngineStatus, PickProduct, QueryOutcome, RealAICheck, ScoreRates, Verdict
from app.schemas.api import (AgentRunOut, AuditCreate, AuditDetail, AuditOut, AuditResults, RealAIOut,
                             TrailCall, TrailOut)
from app.scrapingdog.http import ENDPOINTS
from app.schemas.product import ListingChecks, ProductSnapshot

router = APIRouter(prefix="/audits", tags=["audits"])


def _audit_out(row: dict) -> AuditOut:
    snap = row.get("snapshot") or {}
    return AuditOut(id=row["id"], tracked_product_id=row["tracked_product_id"], status=row["status"],
                    created_at=row["created_at"], finished_at=row.get("finished_at"),
                    credits_used=row.get("credits_used") or 0, error=row.get("error"),
                    asin=snap.get("asin") or (row.get("tracked_products") or {}).get("asin"),
                    title=snap.get("title"), main_image=snap.get("main_image"))


@router.post("", response_model=AuditOut)
async def create_audit(body: AuditCreate, user: CurrentUser = Depends(current_user)) -> AuditOut:
    db = await get_service_client()
    tp = (await db.table("tracked_products").select("*").eq("id", body.tracked_product_id)
          .eq("user_id", user.id).execute()).data
    if not tp:
        raise HTTPException(404, "Tracked product not found")
    from app.pipeline.usage import enforce_audit_limit
    await enforce_audit_limit(db, user.id, user.email)
    running = (await db.table("audits").select("id").eq("tracked_product_id", body.tracked_product_id)
               .eq("status", "running").execute()).data
    if running and running[0]["id"] in events.CHANNELS and not events.CHANNELS[running[0]["id"]].done:
        raise HTTPException(409, "An audit for this product is already running")
    row = (await db.table("audits").insert({"user_id": user.id, "tracked_product_id": body.tracked_product_id,
                                            "status": "running"}).execute()).data[0]
    events.channel(row["id"])  # create before the client connects
    start_audit(row["id"], user.id, tp[0])
    return _audit_out(row | {"tracked_products": {"asin": tp[0]["asin"]}})


@router.post("/{audit_id}/rerun", response_model=AuditOut)
async def rerun_audit(audit_id: str, user: CurrentUser = Depends(current_user)) -> AuditOut:
    """Run a failed audit again for the same product. It reuses the failed audit's personas, so the same searches
    hit the 24 h Scrapingdog cache: calls already made cost no new credits."""
    db = await get_service_client()
    old = (await db.table("audits").select("*, tracked_products(*)").eq("id", audit_id).eq("user_id", user.id).execute()).data
    if not old:
        raise HTTPException(404, "Audit not found")
    old = old[0]
    from app.pipeline.recover import is_orphaned, recover_audit
    if is_orphaned(old):
        await recover_audit(audit_id)
        old["status"] = "failed"
    if old["status"] == "running":
        raise HTTPException(409, "This audit is still running")
    if old["status"] != "failed":
        failed_agents = (await db.table("agent_runs").select("id").eq("audit_id", audit_id).eq("phase", "before")
                         .eq("status", "failed").limit(1).execute()).data
        if not failed_agents:
            raise HTTPException(409, "Only a failed or partial audit can be run again")
    tp = old.get("tracked_products")
    if not tp:
        raise HTTPException(404, "The product of this audit is no longer tracked")
    from app.pipeline.usage import enforce_audit_limit
    await enforce_audit_limit(db, user.id, user.email)
    running = (await db.table("audits").select("id").eq("tracked_product_id", tp["id"]).eq("status", "running").execute()).data
    if any(r["id"] in events.CHANNELS and not events.CHANNELS[r["id"]].done for r in running):
        raise HTTPException(409, "An audit for this product is already running")
    has_personas = (await db.table("personas").select("persona_id").eq("audit_id", audit_id).limit(1).execute()).data
    row = (await db.table("audits").insert({"user_id": user.id, "tracked_product_id": tp["id"],
                                            "status": "running"}).execute()).data[0]
    events.channel(row["id"])
    start_audit(row["id"], user.id, tp, frozen_personas_from=audit_id if has_personas else None,
                persona_note="Running the failed audit again with the same buyer personas; searches already made "
                             "come from the 24 h cache (no new credits)")
    return _audit_out(row | {"tracked_products": {"asin": tp["asin"]}})


@router.get("", response_model=list[AuditOut])
async def list_audits(user: CurrentUser = Depends(current_user)) -> list[AuditOut]:
    db = await get_service_client()
    rows = (await db.table("audits").select("*, tracked_products(asin)").eq("user_id", user.id)
            .order("created_at", desc=True).limit(100).execute()).data
    return [_audit_out(r) for r in rows]


async def _detail(db, audit_id: str, user_id: str) -> AuditDetail:
    rows = (await db.table("audits").select("*, tracked_products(asin)").eq("id", audit_id)
            .eq("user_id", user_id).execute()).data
    if not rows:
        raise HTTPException(404, "Audit not found")
    a = rows[0]
    personas = (await db.table("personas").select("data").eq("audit_id", audit_id).order("persona_id").execute()).data
    runs = (await db.table("agent_runs").select("persona_id,status,steps,result,error").eq("audit_id", audit_id)
            .eq("phase", "before").order("persona_id").execute()).data
    return AuditDetail(
        audit=_audit_out(a),
        snapshot=ProductSnapshot.model_validate(a["snapshot"]) if a.get("snapshot") else None,
        checks=ListingChecks.model_validate(a["checks"]) if a.get("checks") else None,
        personas=[Persona.model_validate(p["data"]) for p in personas],
        runs=[AgentRunOut.model_validate(r) for r in runs],
    )


@router.get("/{audit_id}", response_model=AuditDetail)
async def get_audit(audit_id: str, user: CurrentUser = Depends(current_user)) -> AuditDetail:
    return await _detail(await get_service_client(), audit_id, user.id)


@router.get("/{audit_id}/stream")
async def stream_audit(audit_id: str, user: CurrentUser = Depends(current_user_sse),
                       last_event_id: str | None = Header(default=None),
                       last_event_id_q: str | None = Query(default=None, alias="last_event_id")):
    """SSE. Live events while the audit runs in this process; if the channel is gone (finished
    long ago or server restarted) the stored state is replayed as a `snapshot` event."""
    db = await get_service_client()
    detail = await _detail(db, audit_id, user.id)  # ownership check
    ch = events.CHANNELS.get(audit_id)
    raw_last = last_event_id or last_event_id_q
    last = int(raw_last) if raw_last and raw_last.isdigit() else 0
    # no proxy/CDN buffering or transformation of the event stream
    headers = {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"}

    if ch is not None:
        return StreamingResponse(ch.stream(last), media_type="text/event-stream", headers=headers)

    # channel gone (finished, or server restarted): replay everything from the DB, credits from api_calls
    calls = (await db.table("api_calls").select("credits").eq("audit_id", audit_id).execute()).data
    detail.audit.credits_used = sum(c["credits"] or 0 for c in calls)

    async def replay():
        yield "retry: 3000\n\n"
        yield events.Event(1, "snapshot", detail.model_dump(mode="json")).sse()
        if detail.audit.status == "running":
            # the process that ran it is gone: report honestly, and score the finished agents in the background
            from app.pipeline.recover import recover_later
            recover_later(audit_id)
            yield events.Event(2, "audit_failed", {"error": "This audit stopped when the server restarted. "
                                                            "Finished agents are being scored; you can also run it again."}).sse()
        else:
            name = "audit_done" if detail.audit.status == "done" else "audit_failed"
            yield events.Event(2, name, {"credits_used": detail.audit.credits_used, "error": detail.audit.error}).sse()
            return

    return StreamingResponse(replay(), media_type="text/event-stream", headers=headers)


# ----------------------------------------------------------------- Phase 2 endpoints
async def _verdict_row(db, audit_id: str, user_id: str) -> dict | None:
    rows = (await db.table("verdicts").select("data,score").eq("audit_id", audit_id).eq("user_id", user_id).execute()).data
    return rows[0] if rows else None


@router.get("/{audit_id}/results", response_model=AuditResults)
async def audit_results(audit_id: str, user: CurrentUser = Depends(current_user)) -> AuditResults:
    db = await get_service_client()
    detail = await _detail(db, audit_id, user.id)
    v = await _verdict_row(db, audit_id, user.id)
    data = (v or {}).get("data") or {}
    picks_by: dict[str, list[str]] = {}
    for r in detail.runs:
        if r.result and r.result.pick_asin and detail.snapshot and r.result.pick_asin != detail.snapshot.asin:
            picks_by.setdefault(r.result.pick_asin, []).append(r.persona_id)
    picks: list[PickProduct] = []
    if picks_by:
        rows = (await db.table("products").select("asin,snapshot").eq("domain", "in").in_("asin", list(picks_by)).execute()).data
        for row in rows:
            sn = ProductSnapshot.model_validate(row["snapshot"])
            picks.append(PickProduct(asin=sn.asin, title=sn.title, price=sn.price, rating=sn.rating,
                                     review_count=sn.review_count, image=sn.main_image,
                                     amazons_choice=sn.badges.amazons_choice, has_aplus=sn.has_aplus,
                                     image_count=len(sn.images), picked_by=picks_by[sn.asin]))
        picks.sort(key=lambda x: -len(x.picked_by))
    return AuditResults(
        audit=detail.audit, snapshot=detail.snapshot, checks=detail.checks,
        score=ScoreRates.model_validate(v["score"]) if v and v.get("score") else None,
        verdict=Verdict.model_validate(data["verdict"]) if data.get("verdict") else None,
        per_query=[QueryOutcome.model_validate(q) for q in data.get("per_query") or []],
        engines=[EngineStatus.model_validate(e) for e in data.get("engines") or []],
        picks=picks, personas=detail.personas, runs=detail.runs)


@router.get("/{audit_id}/real-ai", response_model=RealAIOut)
async def audit_real_ai(audit_id: str, user: CurrentUser = Depends(current_user)) -> RealAIOut:
    db = await get_service_client()
    detail = await _detail(db, audit_id, user.id)
    v = await _verdict_row(db, audit_id, user.id)
    data = (v or {}).get("data") or {}
    return RealAIOut(engines=[EngineStatus.model_validate(e) for e in data.get("engines") or []],
                     checks=[RealAICheck.model_validate(c) for c in data.get("real_ai") or []],
                     personas=detail.personas,
                     seller_title=detail.snapshot.title if detail.snapshot else None,
                     seller_brand=detail.snapshot.brand if detail.snapshot else None)


@router.get("/{audit_id}/trail", response_model=TrailOut)
async def audit_trail(audit_id: str, field: str, user: CurrentUser = Depends(current_user)) -> TrailOut:
    """The Scrapingdog call(s) behind a number. field: product:<ASIN> | search:<persona_id> | market |
    ai_mode:<persona_id> | chatgpt:<persona_id>."""
    db = await get_service_client()
    detail = await _detail(db, audit_id, user.id)
    q = db.table("api_calls").select("*").eq("audit_id", audit_id).order("id")
    kind, _, arg = field.partition(":")
    if kind == "product" and arg:
        q = q.eq("api", "amazon_product").eq("params->>asin", arg)
        desc = f"Amazon Product API for ASIN {arg}"
    elif kind == "search" and arg:
        v = await _verdict_row(db, audit_id, user.id)
        used = {x["persona_id"]: x["query"] for x in ((v or {}).get("data") or {}).get("per_query") or []}
        persona = next((p for p in detail.personas if p.persona_id == arg), None)
        if not persona:
            raise HTTPException(404, "unknown persona")
        queries = list(dict.fromkeys([persona.query, used.get(arg, persona.query)]))
        q = q.eq("api", "amazon_search").in_("params->>query", queries)
        desc = f"Amazon Search API for \u201c{queries[-1]}\u201d"
    elif kind == "market":
        q = q.eq("api", "google_shopping")
        desc = "Google Shopping API (one shared call per audit)"
    elif kind in ("ai_mode", "chatgpt") and arg:
        v = await _verdict_row(db, audit_id, user.id)
        ids = [c["api_call_id"] for c in (((v or {}).get("data") or {}).get("real_ai") or [])
               if c["engine"] == kind and c["persona_id"] == arg and c.get("api_call_id")]
        q = q.eq("api", "google_ai_mode" if kind == "ai_mode" else "chatgpt").in_("id", ids or [-1])
        desc = f"{'Google AI Mode' if kind == 'ai_mode' else 'ChatGPT'} API for {arg}"
    else:
        raise HTTPException(422, "unknown trail field")
    rows = (await q.execute()).data
    keys = list({r["cache_key"] for r in rows if r.get("cache_key")})
    fetched = {}
    if keys:
        crow = (await db.table("api_cache").select("cache_key,created_at").in_("cache_key", keys).execute()).data
        fetched = {c["cache_key"]: c["created_at"] for c in crow}
    return TrailOut(field=field, description=desc, calls=[
        TrailCall(id=r["id"], api=r["api"], endpoint=f"https://api.scrapingdog.com{ENDPOINTS.get(r['api'], '')}",
                  params=r["params"], credits=r["credits"], cached=r["cached"], latency_ms=r.get("latency_ms"),
                  status=r.get("status"), called_at=r["created_at"],
                  data_fetched_at=fetched.get(r.get("cache_key")) if r["cached"] else r["created_at"])
        for r in rows])
