import asyncio

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import StreamingResponse

from app.core.auth import CurrentUser, current_user, current_user_sse
from app.core.supabase import get_service_client
from app.pipeline import events
from app.pipeline.fixer import FixRun, accepted_text, public_error
from app.pipeline.questions import clean_answer, merge_questions
from app.schemas.analysis import FixAccept, FixChange, FixResult, SellerAnswer, YesNoAnswers

router = APIRouter(prefix="/audits", tags=["fix"])
_TASKS: set[asyncio.Task] = set()


async def _owned_audit(db, audit_id: str, user_id: str) -> dict:
    rows = (await db.table("audits").select("id,status").eq("id", audit_id).eq("user_id", user_id).execute()).data
    if not rows:
        raise HTTPException(404, "Audit not found")
    return rows[0]


def ensure_open_questions(fr: FixResult) -> FixResult:
    """Fixes saved before merged questions existed only hold the raw question texts: merge them on read."""
    if not fr.open_questions and fr.fix and fr.fix.questions_for_seller:
        have = {a.id for a in fr.seller_answers}
        fr.open_questions = [q for q in merge_questions(fr.fix.questions_for_seller) if q.id not in have]
    return fr


async def _latest(db, audit_id: str) -> dict | None:
    rows = (await db.table("fixes").select("id,data,created_at").eq("audit_id", audit_id)
            .order("created_at", desc=True).limit(1).execute()).data
    return rows[0] if rows else None


@router.post("/{audit_id}/fix", response_model=FixResult)
async def start_fix(audit_id: str, user: CurrentUser = Depends(current_user)) -> FixResult:
    db = await get_service_client()
    a = await _owned_audit(db, audit_id, user.id)
    if a["status"] != "done":
        raise HTTPException(409, "The audit must finish before a fix can be generated")
    if not (await db.table("verdicts").select("id").eq("audit_id", audit_id).execute()).data:
        raise HTTPException(409, "This audit has no verdict yet; re-run the audit first")
    ch = events.CHANNELS.get(f"fix:{audit_id}")
    if ch is not None and not ch.done:
        raise HTTPException(409, "A fix is already being generated for this audit")
    events.CHANNELS.pop(f"fix:{audit_id}", None)
    run = FixRun(audit_id, user.id)
    task = asyncio.get_running_loop().create_task(run.run())
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)
    return FixResult(audit_id=audit_id, status="running", original_title="", original_bullets=[])


@router.get("/{audit_id}/fix", response_model=FixResult)
async def get_fix(audit_id: str, user: CurrentUser = Depends(current_user)) -> FixResult:
    db = await get_service_client()
    await _owned_audit(db, audit_id, user.id)
    row = await _latest(db, audit_id)
    if not row:
        raise HTTPException(404, "No fix generated for this audit yet")
    fr = FixResult.model_validate(row["data"])
    if fr.status == "failed":  # fixes saved before the friendly-error change still hold the raw provider error
        msg, details = public_error(fr.error)
        fr.error, fr.error_details = msg, (fr.error_details or details)
    fr.accepted_text = accepted_text(fr.original_title, fr.original_bullets, fr.changes, fr.accepted_changes)
    return ensure_open_questions(fr)


@router.post("/{audit_id}/fix/accept", response_model=FixResult)
async def accept_fix(audit_id: str, body: FixAccept, user: CurrentUser = Depends(current_user)) -> FixResult:
    db = await get_service_client()
    await _owned_audit(db, audit_id, user.id)
    row = await _latest(db, audit_id)
    if not row:
        raise HTTPException(404, "No fix generated for this audit yet")
    fr = FixResult.model_validate(row["data"])
    valid = {c.id for c in fr.changes}
    unknown = [x for x in body.accepted if x not in valid]
    if unknown:
        raise HTTPException(422, f"Unknown change ids: {unknown}")
    fr.accepted_changes = [c.id for c in fr.changes if c.id in set(body.accepted)]
    fr.accepted_text = accepted_text(fr.original_title, fr.original_bullets, fr.changes, fr.accepted_changes)
    await db.table("fixes").update({"data": fr.model_dump(mode="json")}).eq("id", row["id"]).execute()
    return ensure_open_questions(fr)


@router.get("/{audit_id}/fix/stream")
async def fix_stream(audit_id: str, user: CurrentUser = Depends(current_user_sse),
                     last_event_id: str | None = Header(default=None),
                     last_event_id_q: str | None = Query(default=None, alias="last_event_id")):
    db = await get_service_client()
    await _owned_audit(db, audit_id, user.id)
    headers = {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"}
    raw = last_event_id or last_event_id_q
    last = int(raw) if raw and raw.isdigit() else 0
    ch = events.CHANNELS.get(f"fix:{audit_id}")
    if ch is not None:
        return StreamingResponse(ch.stream(last), media_type="text/event-stream", headers=headers)
    row = await _latest(db, audit_id)
    status = (row or {}).get("data", {}).get("status")

    async def replay():
        yield "retry: 3000\n\n"
        name = "rerun_done" if status == "done" else "fix_failed"
        msg = "Fix ready" if status == "done" else ((row or {}).get("data", {}).get("error") or "No fix is running")
        yield events.Event(1, name, {"message": msg}).sse()

    return StreamingResponse(replay(), media_type="text/event-stream", headers=headers)


@router.post("/{audit_id}/fix/answers", response_model=FixResult)
async def answer_questions(audit_id: str, body: YesNoAnswers, user: CurrentUser = Depends(current_user)) -> FixResult:
    """Save the seller's answers. A "yes" on a left-out claim and a typed answer to an open question both become
    seller-provided facts (same standing as the USP) that the next generated fix may use. Empty or skipped answers
    are ignored: nothing the seller did not type reaches the listing."""
    db = await get_service_client()
    await _owned_audit(db, audit_id, user.id)
    row = await _latest(db, audit_id)
    if not row:
        raise HTTPException(404, "No fix generated for this audit yet")
    fr = ensure_open_questions(FixResult.model_validate(row["data"]))
    by = {q.id: q for q in fr.yes_no}
    oq = {q.id: q for q in fr.open_questions}
    kept = {a.id for a in fr.seller_answers}  # answers carried from an earlier fix (their question is answered)
    unknown = ([k for k in body.answers if k not in by] + [k for k in body.skip if k not in oq]
               + [k for k, v in body.values.items() if k not in oq and not (k in kept and not (v or "").strip())])
    if unknown:
        raise HTTPException(422, f"Unknown question ids: {unknown}")
    for k, v in body.answers.items():
        by[k].answer = v
    fr.seller_facts = sorted({*fr.seller_facts, *[q.claim for q in fr.yes_no if q.answer == "yes"]}
                             - {q.claim for q in fr.yes_no if q.answer == "no"})
    for k, raw in body.values.items():
        if k not in oq:  # clearing a carried answer
            fr.seller_answers = [a for a in fr.seller_answers if a.id != k]
            continue
        try:
            oq[k].answer = clean_answer(oq[k], raw)
        except ValueError as e:
            raise HTTPException(422, str(e))
        if oq[k].answer:
            oq[k].skipped = False
    for k, sk in body.skip.items():
        oq[k].skipped = sk
        if sk:
            oq[k].answer = None
    current = set(oq)
    fr.seller_answers = ([a for a in fr.seller_answers if a.id not in current]
                         + [SellerAnswer(id=q.id, topic=q.topic, question=q.question, value=q.answer)
                            for q in fr.open_questions if q.answer])
    fr.accepted_text = accepted_text(fr.original_title, fr.original_bullets, fr.changes, fr.accepted_changes)
    await db.table("fixes").update({"data": fr.model_dump(mode="json")}).eq("id", row["id"]).execute()
    return fr
