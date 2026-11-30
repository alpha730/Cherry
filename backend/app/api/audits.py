from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import StreamingResponse

from app.core.auth import CurrentUser, current_user, current_user_sse
from app.core.supabase import get_service_client
from app.pipeline import events
from app.pipeline.audit import start_audit
from app.schemas.agent import Persona
from app.schemas.api import AgentRunOut, AuditCreate, AuditDetail, AuditOut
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
    running = (await db.table("audits").select("id").eq("tracked_product_id", body.tracked_product_id)
               .eq("status", "running").execute()).data
    if running and running[0]["id"] in events.CHANNELS and not events.CHANNELS[running[0]["id"]].done:
        raise HTTPException(409, "An audit for this product is already running")
    row = (await db.table("audits").insert({"user_id": user.id, "tracked_product_id": body.tracked_product_id,
                                            "status": "running"}).execute()).data[0]
    events.channel(row["id"])  # create before the client connects
    start_audit(row["id"], user.id, tp[0])
    return _audit_out(row | {"tracked_products": {"asin": tp[0]["asin"]}})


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
    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}

    if ch is not None:
        return StreamingResponse(ch.stream(last), media_type="text/event-stream", headers=headers)

    async def replay():
        yield events.Event(1, "snapshot", detail.model_dump(mode="json")).sse()
        if detail.audit.status == "running":
            # the process that ran it is gone: report honestly instead of waiting forever
            yield events.Event(2, "audit_failed", {"error": "This audit stopped when the server restarted. Run it again."}).sse()
        else:
            name = "audit_done" if detail.audit.status == "done" else "audit_failed"
            yield events.Event(2, name, {"credits_used": detail.audit.credits_used, "error": detail.audit.error}).sse()

    return StreamingResponse(replay(), media_type="text/event-stream", headers=headers)
