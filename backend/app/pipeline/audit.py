"""Audit orchestration: snapshot -> category -> price band -> 8 personas -> 8 buyer agents in parallel.
Every step is saved (audits / personas / agent_runs) and published to the audit's SSE channel."""
import asyncio
import logging
import statistics
import time
from datetime import UTC, datetime

from app.core.config import get_settings
from app.core.supabase import get_service_client
from app.llm.router import LLMAllFailed, LLMRouter, get_router
from app.pipeline import events
from app.pipeline.agent import AgentFailed, BuyerAgent
from app.pipeline.ingest import IngestError, fetch_product
from app.pipeline.personas import PersonaError, build_personas, category_for, default_price_band
from app.pipeline.personas import brand_terms_for
from app.pipeline.realai import RealAIRunner
from app.pipeline.scoring import build_evidence, build_verdict, compute_score, per_query
from app.schemas.agent import AgentResult, AgentStep
from app.schemas.product import ProductSnapshot
from app.scrapingdog.client import ScrapingdogClient, ScrapingdogError, get_scrapingdog
from app.scrapingdog.normalize import category_words, market_context, search_results
from app.schemas.product import MarketContext

log = logging.getLogger(__name__)
_TASKS: set[asyncio.Task] = set()


def start_audit(audit_id: str, user_id: str, tracked: dict, frozen_personas_from: str | None = None,
                persona_note: str | None = None) -> None:
    run = AuditRun(audit_id, user_id, tracked, frozen_personas_from=frozen_personas_from)
    run.persona_note = persona_note
    task = asyncio.get_running_loop().create_task(run.run())
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)


class AuditRun:
    def __init__(self, audit_id: str, user_id: str, tracked: dict, sd: ScrapingdogClient | None = None,
                 router: LLMRouter | None = None, frozen_personas_from: str | None = None) -> None:
        self.audit_id, self.user_id, self.tracked = audit_id, user_id, tracked
        self.frozen_personas_from = frozen_personas_from  # weekly watchdog: reuse the same personas
        self.sd, self.router = sd or get_scrapingdog(), router or get_router()
        self.ch = events.channel(audit_id)
        self.credits = 0
        self.t0 = time.perf_counter()
        self.market: asyncio.Future | None = None
        self.persona_note: str | None = None
        self.sd.credit_listeners[audit_id] = self._on_credits

    def _on_credits(self, credits: int) -> None:
        self.credits += credits
        self.ch.publish("credits_update", {"credits_used": self.credits})

    async def audit_step(self, message: str, data: dict | None = None) -> None:
        self.ch.publish("audit_step", {"message": message, "data": data or {}})

    async def on_switch(self, frm: str, to: str, reason: str) -> None:
        await self.audit_step(f"switched to backup model {to}", {"from": frm, "to": to, "reason": reason})

    async def _market(self, query: str, amazon_median: int | None) -> MarketContext | None:
        """The audit's ONE shared Google Shopping call (category query). Offers are kept only if the title
        contains the category words and the price is within 0.3x-3x of the Amazon search median."""
        try:
            r = await self.sd.google_shopping(query, audit_id=self.audit_id, user_id=self.user_id)
        except ScrapingdogError as e:
            await self.audit_step(f"Google Shopping unavailable for “{query}” ({e}); agents will use Amazon data only",
                                  {"error": str(e)})
            return None
        m = market_context(r.data, query, words=category_words(query), amazon_median=amazon_median,
                           api_call_id=r.api_call_id)
        if m.kept_count >= 2:
            await self.audit_step(
                f"Google Shopping: {m.kept_count} of {m.offer_count} offers are comparable “{query}” listings within "
                f"₹{m.band_low:,}–₹{m.band_high:,}; market range ₹{m.min:,}–₹{m.max:,}, median ₹{m.median:,}",
                m.model_dump())
        else:
            await self.audit_step(f"Google Shopping: only {m.kept_count} of {m.offer_count} offers are comparable "
                                  f"“{query}” listings; no market range used", m.model_dump())
        return m

    async def run(self) -> None:
        db = await get_service_client()
        try:
            await self._run(db)
        except (IngestError, PersonaError, LLMAllFailed, ScrapingdogError, ValueError) as e:
            await self._fail(db, str(e))
        except Exception as e:  # unexpected: still shown honestly
            log.exception("audit %s crashed", self.audit_id)
            await self._fail(db, f"internal error: {type(e).__name__}: {e}")
        finally:
            self.sd.credit_listeners.pop(self.audit_id, None)
            events.drop_later(self.audit_id)

    async def _fail(self, db, msg: str) -> None:
        try:
            rows = (await db.table("api_calls").select("credits").eq("audit_id", self.audit_id).execute()).data
            self.credits = sum(r["credits"] or 0 for r in rows)
        except Exception:
            pass
        await db.table("audits").update({"status": "failed", "error": msg[:2000], "credits_used": self.credits,
                                         "finished_at": datetime.now(UTC).isoformat()}).eq("id", self.audit_id).execute()
        self.ch.publish("audit_failed", {"error": msg, "credits_used": self.credits})

    async def _run(self, db) -> None:
        s = get_settings()
        t = self.tracked
        self.ch.publish("audit_started", {"audit_id": self.audit_id, "asin": t["asin"]})

        snap, checks, c = await fetch_product(self.sd, t["asin"], user_id=self.user_id, audit_id=self.audit_id)
        self.ch.publish("product", {"snapshot": snap.model_dump(mode="json"), "checks": checks.model_dump(mode="json")})

        category, _ = await category_for(self.router, snap, audit_id=self.audit_id, user_id=self.user_id,
                                         on_switch=self.on_switch)
        self.category = category
        await db.table("audits").update({"snapshot": snap.model_dump(mode="json"), "checks": checks.model_dump(mode="json"),
                                         "category": category.model_dump()}).eq("id", self.audit_id).execute()

        # Live Amazon search for the category: its organic prices give the median (market filter) and,
        # when the seller gave none, the price band.
        r = await self.sd.amazon_search(category.category, audit_id=self.audit_id, user_id=self.user_id)
        cat_results = search_results(r.data)
        self.category_titles = [x.title for x in cat_results]
        organic = [x.price for x in cat_results if not x.sponsored and x.price]
        amazon_median = int(statistics.median(organic)) if organic else None
        # start the single shared Google Shopping call now; agents await it after their own search
        self.market = asyncio.ensure_future(self._market(category.category, amazon_median))

        lo, hi = t.get("price_min"), t.get("price_max")
        if lo is None or hi is None:
            band = default_price_band(organic)
            if not band:
                raise ValueError(f"Could not derive a price band: Amazon search for “{category.category}” "
                                 "returned too few priced results. Add a price band to the product.")
            lo = lo if lo is not None else band[0]
            hi = hi if hi is not None else band[1]
            await self.audit_step(f"Price band ₹{lo:,}–₹{hi:,} from {len(organic)} live Amazon results for “{category.category}”",
                                  {"price_min": lo, "price_max": hi, "api_call_id": r.api_call_id})

        if self.frozen_personas_from:
            from app.schemas.agent import Persona
            prows = (await db.table("personas").select("data").eq("audit_id", self.frozen_personas_from).execute()).data
            personas = sorted([Persona.model_validate(p["data"]) for p in prows], key=lambda p: p.persona_id)
            if personas:
                await self.audit_step(self.persona_note or f"Using the same {len(personas)} buyer personas as the previous full audit")
        else:
            personas = None
        if not personas:
            personas, _ = await build_personas(self.router, snap, category, lo=lo, hi=hi,
                                               query_language=t.get("query_language") or "mixed",
                                               target_buyer=t.get("target_buyer"), usp=t.get("usp"),
                                               audit_id=self.audit_id, user_id=self.user_id, on_switch=self.on_switch)
        await db.table("personas").insert([
            {"audit_id": self.audit_id, "user_id": self.user_id, "persona_id": p.persona_id, "split": p.split,
             "data": p.model_dump(mode="json")} for p in personas]).execute()
        for p in personas:
            self.ch.publish("persona_created", p.model_dump(mode="json"))

        runner = RealAIRunner(sd=self.sd, router=self.router, snap=snap, brand_terms=brand_terms_for(snap),
                              category_words=category_words(category.category), audit_id=self.audit_id,
                              user_id=self.user_id, step=self.audit_step, reference_titles=self.category_titles)
        real_ai_task = asyncio.ensure_future(runner.run(personas))
        real_ai_task.add_done_callback(lambda t: None if t.cancelled() or t.exception() else self.ch.publish(
            "real_ai_done", {"answers": len(t.result()[0]), "mentions": sum(c.mentioned for c in t.result()[0]),
                             "engines": [e.model_dump() for e in t.result()[1]]}))

        outcomes = await asyncio.gather(*(self._agent(db, i + 1, p, snap) for i, p in enumerate(personas)))
        await asyncio.wait({self.market})  # bounded by the client's own timeout; makes the credit count complete
        done = sum(1 for _, res, _ in outcomes if res is not None)
        try:
            checks, engines = await real_ai_task
        except Exception as e:  # never hide it
            log.exception("real-AI checks failed")
            checks, engines = [], []
            await self.audit_step(f"Real-AI checks failed: {type(e).__name__}: {e}")
        if checks:
            await db.table("real_ai_checks").insert([
                {"audit_id": self.audit_id, "user_id": self.user_id, "engine": c.engine, "query": c.query,
                 "mentioned": c.mentioned, "match_method": c.match_method, "matched_text": c.matched_text,
                 "answer": c.answer, "api_call_id": c.api_call_id} for c in checks]).execute()

        if done:
            await self._analyse(db, snap, category, personas, outcomes, checks, engines)

        # credits from the authoritative log
        rows = (await db.table("api_calls").select("credits").eq("audit_id", self.audit_id).execute()).data
        self.credits = sum(r["credits"] or 0 for r in rows)
        status = "done" if done else "failed"
        try:
            from app.pipeline.usage import record_usage
            await record_usage(db, self.user_id, audits=1 if (not self.frozen_personas_from or self.persona_note) else 0,
                               credits=self.credits)
        except Exception:
            log.exception("usage update failed")
        await db.table("audits").update({
            "status": status, "credits_used": self.credits, "finished_at": datetime.now(UTC).isoformat(),
            "error": None if done else "all 8 buyer agents failed"}).eq("id", self.audit_id).execute()
        payload = {"agents_done": done, "agents_failed": len(outcomes) - done, "credits_used": self.credits,
                   "duration_s": round(time.perf_counter() - self.t0, 1)}
        if done:
            self.ch.publish("audit_done", payload)
        else:
            self.ch.publish("audit_failed", {**payload, "error": "all 8 buyer agents failed"})

    async def _analyse(self, db, snap, category, personas, outcomes, checks, engines) -> None:
        results: dict[str, AgentResult] = {pid: res for pid, res, _ in outcomes if res is not None}
        search_flags: dict[str, dict[str, dict]] = {}
        inspected: dict[str, list[str]] = {}
        queries_used: dict[str, str] = {}
        for pid, _res, steps in outcomes:
            for st in steps:
                d = st.get("data") or {}
                if st["step_type"] == "search" and d.get("results"):
                    search_flags[pid] = {x["asin"]: x for x in d["results"]}
                    queries_used[pid] = d.get("query") or queries_used.get(pid, "")
                if st["step_type"] == "inspect":
                    inspected[pid] = d.get("inspected") or []
        asins = sorted({a for lst in inspected.values() for a in lst} | {r.pick_asin for r in results.values() if r.pick_asin})
        prod_rows = (await db.table("products").select("asin,snapshot").eq("domain", "in").in_("asin", asins).execute()).data if asins else []
        products = {r["asin"]: ProductSnapshot.model_validate(r["snapshot"]) for r in prod_rows}
        products[snap.asin] = snap
        market = self.market.result() if self.market and self.market.done() and not self.market.exception() else None

        rows = build_evidence(seller=snap, category_words=category_words(category.category), personas=personas,
                              results=results, search_flags=search_flags, products=products, inspected=inspected,
                              market=market)
        verdict = await build_verdict(self.router, rows, results, audit_id=self.audit_id, user_id=self.user_id)
        self.ch.publish("verdict_done", {"reasons": len(verdict.reasons), "dropped": len(verdict.dropped_reasons),
                                         "error": verdict.error})
        score = compute_score(snap.asin, results, checks)
        pq = per_query(snap.asin, personas, results, queries_used)
        await db.table("verdicts").upsert({
            "audit_id": self.audit_id, "user_id": self.user_id,
            "data": {"verdict": verdict.model_dump(mode="json"), "per_query": [q.model_dump() for q in pq],
                     "engines": [e.model_dump() for e in engines],
                     "real_ai": [c.model_dump(mode="json") for c in checks]},
            "score": score.model_dump(mode="json")}, on_conflict="audit_id").execute()
        self.ch.publish("score_done", score.model_dump(mode="json"))

    async def _agent(self, db, index: int, persona, snap) -> tuple[str, AgentResult | None, list[dict]]:
        s = get_settings()
        row = (await db.table("agent_runs").insert({"audit_id": self.audit_id, "user_id": self.user_id,
                                                    "persona_id": persona.persona_id, "phase": "before",
                                                    "status": "running"}).execute()).data[0]
        steps: list[dict] = []

        async def emit(step: AgentStep) -> None:
            d = step.model_dump(mode="json")
            steps.append(d)
            self.ch.publish("agent_step", d)
            await db.table("agent_runs").update({"steps": steps}).eq("id", row["id"]).execute()

        agent = BuyerAgent(index=index, persona=persona, seller=snap, sd=self.sd, router=self.router,
                           audit_id=self.audit_id, user_id=self.user_id, emit=emit, market=self.market,
                           category=self.category)
        try:
            # no outer timeout: the agent enforces its own LLM-time budget; Scrapingdog calls have their own
            result = await agent.run()
        except Exception as e:
            reason = (str(e) if isinstance(e, (AgentFailed, LLMAllFailed, ScrapingdogError))
                      else f"{type(e).__name__}: {e}")
            await db.table("agent_runs").update({"status": "failed", "error": reason[:2000], "steps": steps,
                                                 "finished_at": datetime.now(UTC).isoformat()}).eq("id", row["id"]).execute()
            self.ch.publish("agent_failed", {"persona_id": persona.persona_id, "error": reason})
            return persona.persona_id, None, steps
        await db.table("agent_runs").update({"status": "done", "result": result.model_dump(mode="json"), "steps": steps,
                                             "finished_at": datetime.now(UTC).isoformat()}).eq("id", row["id"]).execute()
        pick = next((st["data"].get("pick") for st in reversed(steps) if st["step_type"] == "decide"), None)
        self.ch.publish("agent_done", {**result.model_dump(mode="json"), "llm_seconds": round(agent.llm_seconds, 1),
                                       "llm_calls": agent.llm_calls, "pick": pick})
        return persona.persona_id, result, steps
