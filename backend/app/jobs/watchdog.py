"""Watchdog: daily check (fresh product fetch + real-AI on the frozen personas; D/S/P carried from the last
full audit) and weekly full audit with the same frozen personas. Credit guard per product per day; alerts when
real-AI mentions change, the price crosses the candidates' median, or the score moves by >= alert_score_points."""
import asyncio
import logging
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.core.config import get_settings
from app.core.supabase import get_service_client
from app.jobs.alerts import send_alert
from app.llm.router import get_router
from app.pipeline.ingest import fetch_product
from app.pipeline.personas import brand_terms_for
from app.pipeline.realai import RealAIRunner
from app.pipeline.usage import record_usage
from app.schemas.agent import Persona
from app.schemas.analysis import ScoreRates
from app.scrapingdog.client import get_scrapingdog
from app.scrapingdog.normalize import category_words

log = logging.getLogger(__name__)
_RUNNING: set[str] = set()


class WatchdogSkipped(RuntimeError):
    pass


async def _latest_full(db, tracked_id: str) -> dict | None:
    rows = (await db.table("audits").select("*").eq("tracked_product_id", tracked_id).eq("status", "done")
            .in_("kind", ["manual", "watchdog_weekly"]).order("created_at", desc=True).limit(1).execute()).data
    return rows[0] if rows else None


async def _credits_today(db, tracked_id: str) -> int:
    since = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    ids = [a["id"] for a in (await db.table("audits").select("id").eq("tracked_product_id", tracked_id)
                             .gte("created_at", since).execute()).data]
    if not ids:
        return 0
    calls = (await db.table("api_calls").select("credits").in_("audit_id", ids).execute()).data
    return sum(c["credits"] or 0 for c in calls)


async def run_daily(tracked_id: str) -> dict:
    """One daily watchdog check. Returns {"audit_id", "status", ...}."""
    if tracked_id in _RUNNING:
        raise WatchdogSkipped("a watchdog run for this product is already in progress")
    _RUNNING.add(tracked_id)
    try:
        return await _run_daily(tracked_id)
    finally:
        _RUNNING.discard(tracked_id)


async def _run_daily(tracked_id: str) -> dict:
    s = get_settings()
    db = await get_service_client()
    tp = (await db.table("tracked_products").select("*").eq("id", tracked_id).execute()).data[0]
    job = ((await db.table("watch_jobs").select("*").eq("tracked_product_id", tracked_id).execute()).data or [{}])[0]
    base = await _latest_full(db, tracked_id)
    if not base:
        raise WatchdogSkipped("run one full audit first; the watchdog reuses its frozen personas")
    v = (await db.table("verdicts").select("data,score").eq("audit_id", base["id"]).execute()).data
    if not v or not v[0].get("score"):
        raise WatchdogSkipped("the last full audit has no score")
    base_score = ScoreRates.model_validate(v[0]["score"])
    personas = [Persona.model_validate(p["data"]) for p in
                (await db.table("personas").select("data").eq("audit_id", base["id"]).execute()).data]
    n_q = min(s.real_ai_queries, len(personas))
    estimate = s.scrapingdog_credits["amazon_product"] + n_q * s.scrapingdog_credits["google_ai_mode"] + \
        s.scrapingdog_credits["chatgpt"]
    cap = job.get("daily_credit_cap") or 120
    spent = await _credits_today(db, tracked_id)
    if spent + estimate > cap:
        why = f"skipped: today's credits {spent} + this run ~{estimate} would exceed the daily cap of {cap}"
        if job:
            await db.table("watch_jobs").update({"last_status": why, "last_run_at": datetime.now(UTC).isoformat()}).eq("id", job["id"]).execute()
        return {"status": "skipped", "reason": why}

    audit = (await db.table("audits").insert({"user_id": tp["user_id"], "tracked_product_id": tracked_id,
                                              "status": "running", "kind": "watchdog_daily"}).execute()).data[0]
    aid = audit["id"]
    sd = get_scrapingdog()
    try:
        # fresh fetch (bypass the 24 h cache: the watchdog must see today's listing)
        r = await sd.call("amazon_product", {"asin": tp["asin"]}, audit_id=aid, user_id=tp["user_id"], use_cache=False)
        from app.scrapingdog.normalize import listing_checks, product_snapshot
        snap = product_snapshot(r.data, tp["asin"])
        await db.table("products").upsert({"asin": snap.asin, "domain": snap.domain, "snapshot": snap.model_dump(mode="json"),
                                           "source_api_call_id": r.api_call_id, "fetched_at": datetime.now(UTC).isoformat()},
                                          on_conflict="asin,domain").execute()
        cat = (base.get("category") or {}).get("category") or ""

        async def step(msg, data=None):
            log.info("watchdog %s: %s", aid, msg)
        runner = RealAIRunner(sd=sd, router=get_router(), snap=snap, brand_terms=brand_terms_for(snap),
                              category_words=category_words(cat), audit_id=aid, user_id=tp["user_id"], step=step,
                              # one fresh set of AI answers per day: a second check the same day (run-now,
                              # scheduler + cron) reuses answers younger than 20 h instead of paying 10 credits each
                              cache_max_age_h=max(1.0, s.watchdog_daily_interval_h - 4))
        checks, engines = await runner.run(personas)
        answers = len(checks)
        mentions = sum(c.mentioned for c in checks)
        R = mentions / answers if answers else 0.0
        score = 100 * (s.weight_discovery * base_score.discovery + s.weight_shortlist * base_score.shortlist +
                       s.weight_pick * base_score.pick + s.weight_real_ai * R)
        new_score = base_score.model_copy(update={"real_ai": round(R, 4), "real_ai_mentions": mentions,
                                                  "real_ai_answers": answers, "cherry_score": round(score, 1),
                                                  "real_ai_brand_only": sum(c.brand_mentioned and not c.mentioned for c in checks)})
        # price position vs the candidates' median from the last full audit's evidence
        bv = v[0]["data"]["verdict"]
        price_row = next((x for x in bv.get("evidence_table", []) if x["key"] == "price"), None)
        median = price_row["numbers"][1] if price_row else None
        above = (snap.price > median) if (snap.price is not None and median) else None
        data = {"verdict": bv, "per_query": v[0]["data"].get("per_query"), "engines": [e.model_dump() for e in engines],
                "real_ai": [c.model_dump(mode="json") for c in checks],
                "watchdog": {"base_audit_id": base["id"], "price": snap.price, "candidates_median": median,
                             "price_above_median": above, "carried": ["discovery", "shortlist", "pick"]}}
        await db.table("real_ai_checks").insert([
            {"audit_id": aid, "user_id": tp["user_id"], "engine": c.engine, "query": c.query, "mentioned": c.mentioned,
             "match_method": c.match_method, "matched_text": c.matched_text, "answer": c.answer,
             "api_call_id": c.api_call_id} for c in checks]).execute() if checks else None
        await db.table("verdicts").insert({"audit_id": aid, "user_id": tp["user_id"], "data": data,
                                           "score": new_score.model_dump(mode="json")}).execute()
        credits = sum(c["credits"] or 0 for c in (await db.table("api_calls").select("credits").eq("audit_id", aid).execute()).data)
        await db.table("audits").update({"status": "done", "snapshot": snap.model_dump(mode="json"),
                                         "checks": listing_checks(snap).model_dump(mode="json"), "category": base.get("category"),
                                         "credits_used": credits, "finished_at": datetime.now(UTC).isoformat()}).eq("id", aid).execute()
        await record_usage(db, tp["user_id"], credits=credits, watchdog_runs=1)
        alerts = await _alerts(db, tp, job, aid, new_score, mentions, answers, above, snap.price, median)
        if job:
            await db.table("watch_jobs").update({
                "last_run_at": datetime.now(UTC).isoformat(), "last_status": f"ok: score {new_score.cherry_score}, "
                f"{mentions}/{answers} real-AI mentions, {credits} credits",
                "last_values": {"score": new_score.cherry_score, "mentions": mentions, "answers": answers,
                                "price_above_median": above},
                "next_run_at": (datetime.now(UTC) + timedelta(hours=s.watchdog_daily_interval_h)).isoformat()}).eq("id", job["id"]).execute()
        return {"status": "done", "audit_id": aid, "cherry_score": new_score.cherry_score, "credits": credits, "alerts": alerts}
    except Exception as e:
        log.exception("watchdog daily %s failed", aid)
        await db.table("audits").update({"status": "failed", "error": f"watchdog: {type(e).__name__}: {e}"[:2000],
                                         "finished_at": datetime.now(UTC).isoformat()}).eq("id", aid).execute()
        if job:
            await db.table("watch_jobs").update({"last_status": f"failed: {e}"[:500],
                                                 "last_run_at": datetime.now(UTC).isoformat()}).eq("id", job["id"]).execute()
        return {"status": "failed", "audit_id": aid, "error": str(e)}


async def _alerts(db, tp, job, aid, score, mentions, answers, above, price, median) -> list[dict]:
    s = get_settings()
    last = (job or {}).get("last_values")
    if not last:  # first run: nothing to compare with yet
        return []
    out = []
    email = (job or {}).get("alert_email")
    title = tp.get("asin")
    if last.get("mentions") is not None and (last["mentions"], last.get("answers")) != (mentions, answers):
        out.append(await send_alert(db, user_id=tp["user_id"], tracked_product_id=tp["id"], audit_id=aid, email=email,
                                    kind="real_ai_change", subject=f"Cherry: real-AI mentions changed for {title}",
                                    message=f"Google AI Mode now names your product in {mentions} of {answers} answers "
                                            f"(was {last['mentions']} of {last.get('answers')})."))
    if above is not None and last.get("price_above_median") is not None and above != last["price_above_median"]:
        out.append(await send_alert(db, user_id=tp["user_id"], tracked_product_id=tp["id"], audit_id=aid, email=email,
                                    kind="price_crossed_median", subject=f"Cherry: your price crossed the median for {title}",
                                    message=f"Your price ₹{price:,} is now {'above' if above else 'below'} the candidates' "
                                            f"median of ₹{median:,}."))
    if last.get("score") is not None and abs(score.cherry_score - last["score"]) >= s.alert_score_points:
        out.append(await send_alert(db, user_id=tp["user_id"], tracked_product_id=tp["id"], audit_id=aid, email=email,
                                    kind="score_moved", subject=f"Cherry Score moved for {title}",
                                    message=f"Your Cherry Score moved from {last['score']} to {score.cherry_score}."))
    return out


async def run_weekly(tracked_id: str) -> dict:
    """Full audit with the same frozen personas as the last full audit."""
    from app.pipeline.audit import AuditRun
    db = await get_service_client()
    tp = (await db.table("tracked_products").select("*").eq("id", tracked_id).execute()).data[0]
    base = await _latest_full(db, tracked_id)
    if not base:
        raise WatchdogSkipped("run one full audit first")
    a = (await db.table("audits").insert({"user_id": tp["user_id"], "tracked_product_id": tracked_id, "status": "running",
                                          "kind": "watchdog_weekly"}).execute()).data[0]
    from app.pipeline import events
    events.channel(a["id"])
    await AuditRun(a["id"], tp["user_id"], tp, frozen_personas_from=base["id"]).run()
    await db.table("watch_jobs").update({"last_weekly_at": datetime.now(UTC).isoformat()}).eq("tracked_product_id", tracked_id).execute()
    return {"status": "done", "audit_id": a["id"]}


def _ts(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


async def _claim_daily(db, job: dict, now: datetime) -> bool:
    """Atomic claim (one conditional UPDATE): only one runner (local APScheduler or the GitHub Actions cron)
    gets a due daily job; the others see 0 updated rows and skip it."""
    s = get_settings()
    nxt = now + timedelta(hours=s.watchdog_daily_interval_h)
    rows = (await db.table("watch_jobs").update({"next_run_at": nxt.isoformat()}).eq("id", job["id"])
            .or_(f"next_run_at.is.null,next_run_at.lte.{_ts(now)}").execute()).data
    return bool(rows)


async def _claim_weekly(db, job: dict, now: datetime) -> bool:
    s = get_settings()
    cutoff = now - timedelta(days=s.watchdog_weekly_interval_d)
    rows = (await db.table("watch_jobs").update({"last_weekly_at": now.isoformat()}).eq("id", job["id"])
            .or_(f"last_weekly_at.is.null,last_weekly_at.lte.{_ts(cutoff)}").execute()).data
    return bool(rows)


TICK_STATE: dict = {"running": False, "started_at": None, "finished_at": None, "source": None, "results": []}


async def tick(source: str = "scheduler") -> list[dict]:
    """Run due daily checks and weekly audits. Safe to call from several runners at once: every job is claimed
    atomically in the DB before it runs."""
    s = get_settings()
    db = await get_service_client()
    now = datetime.now(UTC)
    TICK_STATE.update(running=True, started_at=now.isoformat(), finished_at=None, source=source, results=[])
    results = TICK_STATE["results"]
    try:
        jobs = (await db.table("watch_jobs").select("*").eq("enabled", True).execute()).data
        for j in jobs:
            tid = j["tracked_product_id"]
            try:
                if j.get("cadence") in ("daily", "both") and await _claim_daily(db, j, now):
                    out = await run_daily(tid)
                    if out.get("status") == "failed":  # retry in an hour instead of waiting a day
                        await db.table("watch_jobs").update({"next_run_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat()}).eq("id", j["id"]).execute()
                    results.append({"tracked_product_id": tid, "kind": "daily", **{k: v for k, v in out.items() if k != "alerts"}})
                if j.get("cadence") in ("weekly", "both") and await _claim_weekly(db, j, now):
                    out = await run_weekly(tid)
                    results.append({"tracked_product_id": tid, "kind": "weekly", **out})
            except WatchdogSkipped as e:
                await db.table("watch_jobs").update({"last_status": f"skipped: {e}"}).eq("id", j["id"]).execute()
                results.append({"tracked_product_id": tid, "status": "skipped", "reason": str(e)})
            except Exception as e:
                log.exception("watchdog tick failed for %s", tid)
                results.append({"tracked_product_id": tid, "status": "failed", "error": f"{type(e).__name__}"})
        # Amazon guidelines: re-ingested at most once a week (no-op while fresh); never blocks the watchdog
        try:
            from app.guidelines.ingest import refresh_if_stale
            rep = await refresh_if_stale()
            done = [x for x in rep.sources if x.status == "ingested"]
            if done:
                results.append({"kind": "guidelines", "status": "ingested", "sources": [x.key for x in done],
                                "chunks": sum(x.chunks for x in done), "credits": rep.credits})
        except Exception as e:
            log.warning("guideline refresh skipped: %s", type(e).__name__)
    finally:
        TICK_STATE.update(running=False, finished_at=datetime.now(UTC).isoformat())
    log.info("watchdog tick (%s): %d run(s)", source, len(results))
    return results


_scheduler: AsyncIOScheduler | None = None


def start_scheduler() -> None:
    global _scheduler
    if _scheduler is None:
        _scheduler = AsyncIOScheduler(timezone="UTC")
        _scheduler.add_job(tick, "interval", minutes=get_settings().watchdog_check_interval_min, id="watchdog",
                           max_instances=1, coalesce=True)
        _scheduler.start()


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None


async def run_now(tracked_id: str) -> asyncio.Task:
    return asyncio.get_running_loop().create_task(run_daily(tracked_id))
