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
from app.schemas.agent import AgentStep
from app.scrapingdog.client import ScrapingdogClient, ScrapingdogError, get_scrapingdog
from app.scrapingdog.normalize import category_words, market_context, search_results
from app.schemas.product import MarketContext

log = logging.getLogger(__name__)
_TASKS: set[asyncio.Task] = set()


def start_audit(audit_id: str, user_id: str, tracked: dict) -> None:
    task = asyncio.get_running_loop().create_task(AuditRun(audit_id, user_id, tracked).run())
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)


class AuditRun:
    def __init__(self, audit_id: str, user_id: str, tracked: dict, sd: ScrapingdogClient | None = None,
                 router: LLMRouter | None = None) -> None:
        self.audit_id, self.user_id, self.tracked = audit_id, user_id, tracked
        self.sd, self.router = sd or get_scrapingdog(), router or get_router()
        self.ch = events.channel(audit_id)
        self.credits = 0
        self.t0 = time.perf_counter()
        self.market: asyncio.Future | None = None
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
        organic = [x.price for x in search_results(r.data) if not x.sponsored and x.price]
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

        personas, _ = await build_personas(self.router, snap, category, lo=lo, hi=hi,
                                           query_language=t.get("query_language") or "mixed",
                                           target_buyer=t.get("target_buyer"), usp=t.get("usp"),
                                           audit_id=self.audit_id, user_id=self.user_id, on_switch=self.on_switch)
        await db.table("personas").insert([
            {"audit_id": self.audit_id, "user_id": self.user_id, "persona_id": p.persona_id, "split": p.split,
             "data": p.model_dump(mode="json")} for p in personas]).execute()
        for p in personas:
            self.ch.publish("persona_created", p.model_dump(mode="json"))

        results = await asyncio.gather(*(self._agent(db, i + 1, p, snap) for i, p in enumerate(personas)))
        done = sum(1 for ok in results if ok)
        await asyncio.wait({self.market})  # bounded by the client's own timeout; makes the credit count complete
        # credits from the authoritative log
        rows = (await db.table("api_calls").select("credits").eq("audit_id", self.audit_id).execute()).data
        self.credits = sum(r["credits"] or 0 for r in rows)
        status = "done" if done else "failed"
        await db.table("audits").update({
            "status": status, "credits_used": self.credits, "finished_at": datetime.now(UTC).isoformat(),
            "error": None if done else "all 8 buyer agents failed"}).eq("id", self.audit_id).execute()
        payload = {"agents_done": done, "agents_failed": len(results) - done, "credits_used": self.credits,
                   "duration_s": round(time.perf_counter() - self.t0, 1)}
        if done:
            self.ch.publish("audit_done", payload)
        else:
            self.ch.publish("audit_failed", {**payload, "error": "all 8 buyer agents failed"})

    async def _agent(self, db, index: int, persona, snap) -> bool:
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
            return False
        await db.table("agent_runs").update({"status": "done", "result": result.model_dump(mode="json"), "steps": steps,
                                             "finished_at": datetime.now(UTC).isoformat()}).eq("id", row["id"]).execute()
        self.ch.publish("agent_done", {**result.model_dump(mode="json"), "llm_seconds": round(agent.llm_seconds, 1),
                                       "llm_calls": agent.llm_calls})
        return True
