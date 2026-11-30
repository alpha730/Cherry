"""One buyer agent = one LangGraph graph. Code runs every data step (Scrapingdog); the LLM only
judges: (a) shortlist, (b) decide, plus (c) head-to-head only when the seller's product was not found.
Every step is emitted as an AgentStep built from real data."""
import asyncio
import json
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.core.config import get_settings, route_for_buyer_agent
from app.llm.router import LLMRouter, data_block
from app.pipeline.ingest import fetch_product
from app.schemas.agent import (
    AgentResult,
    AgentStep,
    DecideOutput,
    HeadToHeadOutput,
    Persona,
    ShortlistOutput,
)
from app.schemas.product import CompactRecord, ProductSnapshot, SearchResult, ShoppingResult
from app.scrapingdog.client import ScrapingdogClient, ScrapingdogError
from app.scrapingdog.normalize import compact_from_search, compact_from_snapshot, search_results, shopping_results

Emit = Callable[[AgentStep], Awaitable[None]]


class AgentFailed(RuntimeError):
    pass


class State(TypedDict, total=False):
    search: list[SearchResult]
    discovered: bool
    organic_position: int | None
    shopping: list[ShoppingResult]
    shortlist: list[dict]
    inspected: list[CompactRecord]
    decision: DecideOutput
    quote_check: dict
    h2h: HeadToHeadOutput | None
    models: list[str]


def _inr(v: int | None) -> str:
    return f"₹{v:,}" if v is not None else "no price"


def _norm(s: Any) -> str:
    return re.sub(r"[\s,₹]", "", str(s).lower())


def check_quotes(reasons, records: dict[str, CompactRecord]) -> dict[str, dict[str, list[str]]]:
    """Every quoted value must literally occur in that candidate's compact record."""
    out = {}
    for r in reasons:
        rec = records.get(r.asin)
        hay = _norm(json.dumps(rec.model_dump(), ensure_ascii=False)) if rec else ""
        ok = [q for q in r.quoted_values if q and _norm(q) in hay]
        out[r.asin] = {"verified": ok, "unverified": [q for q in r.quoted_values if q not in ok]}
    return out


PERSONA_FIELDS = ("name", "age_band", "city_tier", "budget_inr", "priorities", "deal_breakers", "expertise")

SHORTLIST_SYSTEM = (
    "You are the Indian online shopper described in the persona, shopping on Amazon.in for yourself. "
    "From the Amazon search results, shortlist up to {n} products you would seriously consider, ranked best "
    "first. Respect your budget and deal-breakers. Use only the data given; do not assume facts that are not "
    "in the records. The Google Shopping offers are only price context from other stores and cannot be "
    "shortlisted. Each reason must cite a concrete value from the record (price, stars, review count, badge)."
)

DECIDE_SYSTEM = (
    "You are the Indian online shopper described in the persona. You opened the product pages of your "
    "shortlist. Decide which ONE to buy. pick_asin must be one of the candidates. top3: up to 3 candidate ASINs, "
    "best first, starting with your pick. per_candidate_reasons: one entry per candidate; quoted_values must be "
    "copied exactly from that candidate's record (e.g. a price number, the stars value, the review_count "
    "number, a badge, or a short phrase from a bullet). deciding_factor: one sentence on what decided it."
)

H2H_SYSTEM = (
    "You are the Indian online shopper described in the persona. Besides your top candidates there is one more "
    "product you did not see in your search. Compare all of them and pick ONE to buy. quoted_values must be "
    "copied exactly from the records."
)


class BuyerAgent:
    def __init__(self, *, index: int, persona: Persona, seller: ProductSnapshot, sd: ScrapingdogClient,
                 router: LLMRouter, audit_id: str, user_id: str, emit: Emit, background: set) -> None:
        self.i, self.p, self.seller = index, persona, seller
        self.sd, self.router = sd, router
        self.audit_id, self.user_id = audit_id, user_id
        self._emit = emit
        self.background = background  # Scrapingdog calls still running after the agent moved on
        self.route = route_for_buyer_agent(index)
        self.models: list[str] = []
        self.images: dict[str, str | None] = {seller.asin: seller.main_image}
        self.graph = self._build()

    # ------------------------------------------------------------------ helpers
    async def emit(self, step_type: str, message: str, data: dict | None = None) -> None:
        await self._emit(AgentStep(persona_id=self.p.persona_id, step_type=step_type, message=message,
                                   data=data or {}, timestamp=datetime.now(UTC)))

    async def on_switch(self, frm: str, to: str, reason: str) -> None:
        await self.emit("model_switch", f"switched to backup model {to}", {"from": frm, "to": to, "reason": reason})

    async def llm(self, system: str, user: str, schema, max_tokens: int = 3000):
        s = get_settings()
        obj, meta = await self.router.run_structured(self.route, system, user, schema, max_output_tokens=max_tokens,
                                                     temperature=s.agent_temperature, audit_id=self.audit_id,
                                                     user_id=self.user_id, on_switch=self.on_switch)
        self.models.append(f"{meta.provider}:{meta.model}")
        return obj

    def persona_block(self) -> str:
        return data_block("persona", json.dumps({k: getattr(self.p, k) for k in PERSONA_FIELDS}, ensure_ascii=False))

    # -------------------------------------------------------------------- nodes
    async def n_fetch(self, st: State) -> State:
        """Amazon Search and Google Shopping need only the query, so they run concurrently."""
        search, widen = await asyncio.gather(self._search(), self._widen(), return_exceptions=True)
        if isinstance(search, BaseException):
            raise search
        out: State = dict(search)
        out["shopping"] = widen if not isinstance(widen, BaseException) else []
        return out

    async def _search(self) -> State:
        try:
            r = await self.sd.amazon_search(self.p.query, audit_id=self.audit_id, user_id=self.user_id)
        except ScrapingdogError as e:
            raise AgentFailed(f"Amazon Search failed: {e}")
        results = search_results(r.data)
        if not results:
            raise AgentFailed("Amazon Search returned no products for this query")
        for x in results:
            self.images.setdefault(x.asin, x.image)
        hit = next((x for x in results if x.asin == self.seller.asin), None)
        pos = hit.organic_position if hit else None
        where = (f"your product at organic #{pos}" if hit and pos else
                 "your product only as a sponsored result" if hit else "your product not in the results")
        await self.emit("search", f"Searched Amazon.in for “{self.p.query}”: {len(results)} products, {where}",
                        {"result_count": len(results), "discovered": bool(hit), "organic_position": pos,
                         "cached": r.cached, "api_call_id": r.api_call_id})
        return {"search": results, "discovered": hit is not None, "organic_position": pos}

    async def _widen(self) -> list[ShoppingResult]:
        """Google Shopping is price context only. After `agent_widen_timeout_s` the agent moves on, but the
        request is NOT cancelled: it finishes in the background so its credits are logged and it is cached."""
        budget = get_settings().agent_widen_timeout_s
        task = asyncio.ensure_future(
            self.sd.google_shopping(self.p.query, audit_id=self.audit_id, user_id=self.user_id))
        self.background.add(task)
        task.add_done_callback(self.background.discard)
        done, _ = await asyncio.wait({task}, timeout=budget)
        if not done:
            await self.emit("widen", f"Google Shopping still loading after {budget:.0f}s; continuing with Amazon results only",
                            {"error": "slow", "budget_s": budget})
            return []
        try:
            r = task.result()
        except ScrapingdogError as e:
            await self.emit("widen", f"Google Shopping unavailable ({e}); continuing with Amazon results only",
                            {"error": str(e)})
            return []
        offers = shopping_results(r.data)
        prices = [o.price for o in offers if o.price]
        rng = f", {_inr(min(prices))}–{_inr(max(prices))}" if prices else ""
        await self.emit("widen", f"Checked Google Shopping: {len(offers)} offers{rng}",
                        {"offer_count": len(offers), "cached": r.cached, "api_call_id": r.api_call_id})
        return offers

    async def n_shortlist(self, st: State) -> State:
        n = get_settings().agent_shortlist_max
        records = [compact_from_search(x).model_dump(exclude_none=True) for x in st["search"]]
        context = [{"title": o.title[:120], "store": o.source, "price": o.price} for o in st.get("shopping", [])[:10]]
        user = "\n".join([self.persona_block(),
                          data_block("amazon_search_results", json.dumps(records, ensure_ascii=False)),
                          data_block("google_shopping_price_context", json.dumps(context, ensure_ascii=False))])
        out: ShortlistOutput = await self.llm(SHORTLIST_SYSTEM.format(n=n), user, ShortlistOutput)
        valid = {x.asin for x in st["search"]}
        picked, seen = [], set()
        for item in out.shortlist:
            if item.asin in valid and item.asin not in seen:
                picked.append(item.model_dump())
                seen.add(item.asin)
        picked = picked[:n]
        if not picked:
            raise AgentFailed("the model shortlisted no product that was in the search results")
        await self.emit("shortlist", f"Shortlisted {len(picked)} of {len(st['search'])} within ₹{self.p.budget_inr:,} budget",
                        {"shortlist": picked, "dropped_invalid": len(out.shortlist) - len(picked)})
        return {"shortlist": picked}

    async def n_inspect(self, st: State) -> State:
        k = get_settings().agent_inspect_max
        top = [x["asin"] for x in st["shortlist"][:k]]
        pos = {x.asin: x.organic_position for x in st["search"]}

        async def one(asin):
            if asin == self.seller.asin:
                return compact_from_snapshot(self.seller, pos.get(asin)), 0, True
            snap, _checks, credits = await fetch_product(self.sd, asin, user_id=self.user_id, audit_id=self.audit_id)
            return compact_from_snapshot(snap, pos.get(asin)), credits, credits == 0

        results = await asyncio.gather(*(one(a) for a in top), return_exceptions=True)
        recs, failed, cached = [], [], 0
        for asin, res in zip(top, results):
            if isinstance(res, Exception):
                failed.append({"asin": asin, "error": str(res)[:200]})
                continue
            rec, credits, was_cached = res
            recs.append(rec)
            cached += was_cached
        if not recs:
            raise AgentFailed("could not open any shortlisted product page")
        msg = f"Opened {len(recs)} product pages" + (f" ({cached} from cache)" if cached else "")
        if failed:
            msg += f"; {len(failed)} failed to load"
        await self.emit("inspect", msg, {"inspected": [r.asin for r in recs], "failed": failed})
        return {"inspected": recs}

    async def n_decide(self, st: State) -> State:
        recs = {r.asin: r for r in st["inspected"]}
        user = "\n".join([self.persona_block(), data_block(
            "candidates", json.dumps([r.model_dump(exclude_none=True) for r in st["inspected"]], ensure_ascii=False))])
        out: DecideOutput = await self.llm(DECIDE_SYSTEM, user, DecideOutput)
        if out.pick_asin not in recs:
            raise AgentFailed(f"the model picked {out.pick_asin}, which was not one of its candidates")
        top3 = [a for a in dict.fromkeys([out.pick_asin, *out.top3]) if a in recs][:3]
        out = out.model_copy(update={"top3": top3})
        qc = check_quotes(out.per_candidate_reasons, recs)
        chosen = recs[out.pick_asin]
        who = "your product" if out.pick_asin == self.seller.asin else "a competitor"
        await self.emit("decide", f"Picked {who}: {chosen.title[:70]} ({_inr(chosen.price)})",
                        {"pick_asin": out.pick_asin, "top3": top3, "deciding_factor": out.deciding_factor,
                         "quote_check": qc, "is_seller": out.pick_asin == self.seller.asin,
                         "pick": {"asin": chosen.asin, "title": chosen.title, "price": chosen.price,
                                  "stars": chosen.stars, "image": self.images.get(chosen.asin),
                                  "reason": next((r.reason for r in out.per_candidate_reasons if r.asin == out.pick_asin), None)}})
        return {"decision": out, "quote_check": qc}

    async def n_head_to_head(self, st: State) -> State:
        recs = [r for r in st["inspected"] if r.asin in st["decision"].top3]
        seller_rec = compact_from_snapshot(self.seller, None)
        allrecs = {r.asin: r for r in [*recs, seller_rec]}
        user = "\n".join([self.persona_block(),
                          data_block("your_top_candidates", json.dumps([r.model_dump(exclude_none=True) for r in recs], ensure_ascii=False)),
                          data_block("other_product", json.dumps(seller_rec.model_dump(exclude_none=True), ensure_ascii=False))])
        out: HeadToHeadOutput = await self.llm(H2H_SYSTEM, user, HeadToHeadOutput, max_tokens=2000)
        if out.pick_asin not in allrecs:
            await self.emit("head_to_head", f"Head-to-head answer named an unknown product ({out.pick_asin}); ignored",
                            {"pick_asin": out.pick_asin})
            return {"h2h": None}
        won = out.pick_asin == self.seller.asin
        await self.emit("head_to_head",
                        f"Head-to-head with your product: {'picked yours' if won else 'still picked ' + allrecs[out.pick_asin].title[:50]}",
                        {"pick_asin": out.pick_asin, "reason": out.reason, "quoted_values": out.quoted_values,
                         "is_seller": won, "pick": {"asin": out.pick_asin, "title": allrecs[out.pick_asin].title,
                                                    "price": allrecs[out.pick_asin].price,
                                                    "image": self.images.get(out.pick_asin)}})
        return {"h2h": out}

    # -------------------------------------------------------------------- graph
    def _build(self):
        g = StateGraph(State)
        g.add_node("fetch", self.n_fetch)
        g.add_node("shortlist", self.n_shortlist)
        g.add_node("inspect", self.n_inspect)
        g.add_node("decide", self.n_decide)
        g.add_node("head_to_head", self.n_head_to_head)
        g.add_edge(START, "fetch")
        g.add_edge("fetch", "shortlist")
        g.add_edge("shortlist", "inspect")
        g.add_edge("inspect", "decide")
        g.add_conditional_edges("decide", lambda st: END if st.get("discovered") else "head_to_head",
                                {END: END, "head_to_head": "head_to_head"})
        g.add_edge("head_to_head", END)
        return g.compile()

    async def run(self) -> AgentResult:
        st: State = await self.graph.ainvoke({})
        d: DecideOutput = st["decision"]
        h2h = st.get("h2h")
        return AgentResult(
            persona_id=self.p.persona_id, discovered=st["discovered"], organic_position=st.get("organic_position"),
            top3=d.top3, pick_asin=d.pick_asin,
            per_candidate_reasons={r.asin: r.reason for r in d.per_candidate_reasons if r.asin in d.top3 or r.asin == d.pick_asin},
            deciding_factor=d.deciding_factor, head_to_head_pick=h2h.pick_asin if h2h else None,
            phase="before", models_used=list(dict.fromkeys(self.models)),
        )
