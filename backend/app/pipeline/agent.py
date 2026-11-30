"""One buyer agent = one LangGraph graph. Code runs every data step (Scrapingdog); the LLM only
judges: (a) shortlist, (b) decide, plus (c) head-to-head only when the seller's product was not found.

Rules (Phase 1 spec):
- Google Shopping is ONE shared call per audit (category query); every agent receives that market
  context. Agents do not call Google Shopping themselves.
- The per-agent time limit (`agent_timeout_s`) covers LLM time only: provider request time. Scrapingdog time
  and LLM rate-limiter queue time do not count; each Scrapingdog call keeps its own 60 s timeout.
- A query with 0 Amazon results is regenerated once (`query_regenerated` step); unknown shortlisted ASINs
  get one re-ask, then are dropped.
- Every quoted value must literally occur in the candidate records. If any does not, the agent is
  re-asked once with the list of bad quotes; reasons still unverified are dropped; an agent left with
  zero verified reasons fails (and is excluded from the score).
Every step is emitted as an AgentStep built from real data."""
import asyncio
import json
import re
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.core.config import get_settings, route_for_buyer_agent
from app.llm.router import LLMBudget, LLMBudgetExceeded, LLMRouter, data_block
from app.pipeline.ingest import fetch_product
from app.schemas.agent import (
    AgentResult,
    AgentStep,
    CandidateReason,
    DecideOutput,
    CategoryOutput,
    HeadToHeadOutput,
    Persona,
    QueryOutput,
    ShortlistOutput,
)
from app.schemas.product import CompactRecord, MarketContext, ProductSnapshot, SearchResult
from app.scrapingdog.client import ScrapingdogClient, ScrapingdogError
from app.scrapingdog.normalize import compact_from_search, compact_from_snapshot, search_results
from app.pipeline.personas import brand_terms_for, validate_query

Emit = Callable[[AgentStep], Awaitable[None]]


class AgentFailed(RuntimeError):
    pass


class State(TypedDict, total=False):
    search: list[SearchResult]
    discovered: bool
    organic_position: int | None
    market: MarketContext | None
    shortlist: list[dict]
    inspected: list[CompactRecord]
    decision: DecideOutput
    kept: list[CandidateReason]
    h2h: HeadToHeadOutput | None
    h2h_reason_ok: bool


def short_title(title: str, n: int = 60) -> str:
    """Cut at a word boundary and add an ellipsis (full title stays in step data)."""
    t = " ".join((title or "").split())
    if len(t) <= n:
        return t
    cut = t[:n].rsplit(" ", 1)[0].rstrip(" ,|-–(")
    return (cut or t[:n]) + "…"


def h2h_pair(inspected: list[CompactRecord], pick_asin: str, seller_rec: CompactRecord) -> dict[str, CompactRecord]:
    """Head-to-head = the agent's OWN final pick vs the seller's product (nothing else)."""
    pick = next(r for r in inspected if r.asin == pick_asin)
    return {pick.asin: pick, seller_rec.asin: seller_rec}


def _inr(v: int | None) -> str:
    return f"₹{v:,}" if v is not None else "no price"


def _norm(s: Any) -> str:
    return re.sub(r"[\s,₹]", "", str(s).lower())


def unverified_quotes(quoted_values: list[str], records: list[CompactRecord]) -> list[str]:
    """Quoted values that do not literally occur in any of the given records."""
    hay = _norm(json.dumps([r.model_dump() for r in records], ensure_ascii=False))
    return [q for q in quoted_values if not q or _norm(q) not in hay]


def check_quotes(reasons: list[CandidateReason], records: dict[str, CompactRecord]) -> dict[str, dict[str, list[str]]]:
    """Per-candidate verified / unverified quotes (each reason checked against its own candidate)."""
    out: dict[str, dict[str, list[str]]] = {}
    for r in reasons:
        rec = records.get(r.asin)
        bad = unverified_quotes(r.quoted_values, [rec]) if rec else list(r.quoted_values)
        slot = out.setdefault(r.asin, {"verified": [], "unverified": []})
        slot["verified"] += [q for q in r.quoted_values if q not in bad]
        slot["unverified"] += bad
    return out


def reason_ok(r: CandidateReason, records: dict[str, CompactRecord]) -> bool:
    rec = records.get(r.asin)
    return bool(rec and r.quoted_values and not unverified_quotes(r.quoted_values, [rec]))


PERSONA_FIELDS = ("name", "age_band", "city_tier", "budget_inr", "priorities", "deal_breakers", "expertise")

SHORTLIST_SYSTEM = (
    "You are the Indian online shopper described in the persona, shopping on Amazon.in for yourself. "
    "From the Amazon search results, shortlist up to {n} products you would seriously consider, ranked best "
    "first. Respect your budget and deal-breakers. Use only the data given; do not assume facts that are not "
    "in the records. The market price range (from Google Shopping) is context only. Each reason must cite a concrete value from the record (price, stars, review count, badge)."
)

DECIDE_SYSTEM = (
    "You are the Indian online shopper described in the persona. You opened the product pages of your "
    "shortlist. Decide which ONE to buy. pick_asin must be one of the candidates. top3: up to 3 candidate ASINs, "
    "best first, starting with your pick. per_candidate_reasons: one entry per candidate; quoted_values must be "
    "copied exactly from that candidate's own record (e.g. the price number, the stars value, the review_count "
    "number, a badge, or a short phrase copied from a bullet). deciding_factor: one sentence on what decided it."
)

H2H_SYSTEM = (
    "You are the Indian online shopper described in the persona. You already chose `your_pick`. There is one more "
    "product (`other_product`) you did not see in your search. Compare these TWO and pick ONE to buy: pick_asin must "
    "be one of their two ASINs. quoted_values must be copied exactly from the records."
)

QUERY_SYSTEM = (
    "You are the Indian online shopper described in the persona. Your Amazon.in search returned no products. "
    "Write ONE new search query you would type instead: at most {max_words} words, must contain \"{category}\" or "
    "one of: {keywords}. No brand names."
)

SHORTLIST_REASK = ("\n\nYour previous answer:\n{prev}\nThese ASINs are NOT in the search results: {bad}. "
                   "Shortlist only ASINs that appear in amazon_search_results. Return the full answer again.")

REASK = ("\n\nYour previous answer:\n{prev}\nThese quoted_values do NOT appear in the records: {bad}. "
         "Every quoted value must be copied exactly from the record it describes. Return the full answer again.")


class BuyerAgent:
    def __init__(self, *, index: int, persona: Persona, seller: ProductSnapshot, sd: ScrapingdogClient,
                 router: LLMRouter, audit_id: str, user_id: str, emit: Emit,
                 market: "asyncio.Future[MarketContext | None]", category: CategoryOutput) -> None:
        self.i, self.p, self.seller = index, persona, seller
        self.sd, self.router = sd, router
        self.audit_id, self.user_id = audit_id, user_id
        self._emit = emit
        self.market = market
        self.category = category
        self.query = persona.query
        self.budget = LLMBudget(get_settings().agent_timeout_s)
        self.route = route_for_buyer_agent(index)
        self.models: list[str] = []
        self.llm_calls = 0
        self.images: dict[str, str | None] = {seller.asin: seller.main_image}
        self.graph = self._build()

    # ------------------------------------------------------------------ helpers
    async def emit(self, step_type: str, message: str, data: dict | None = None) -> None:
        await self._emit(AgentStep(persona_id=self.p.persona_id, step_type=step_type, message=message,
                                   data=data or {}, timestamp=datetime.now(UTC)))

    async def on_switch(self, frm: str, to: str, reason: str) -> None:
        await self.emit("model_switch", f"switched to backup model {to}", {"from": frm, "to": to, "reason": reason})

    @property
    def llm_seconds(self) -> float:
        return self.budget.used

    async def llm(self, system: str, user: str, schema, max_tokens: int = 3000):
        """LLM call charged against this agent's LLM-time budget. The router charges provider request time
        only: rate-limiter queue time and Scrapingdog time are never counted."""
        s = get_settings()
        try:
            obj, meta = await self.router.run_structured(
                self.route, system, user, schema, max_output_tokens=max_tokens, temperature=s.agent_temperature,
                audit_id=self.audit_id, user_id=self.user_id, on_switch=self.on_switch, budget=self.budget)
        except LLMBudgetExceeded as e:
            raise AgentFailed(str(e))
        self.llm_calls += 1
        self.models.append(f"{meta.provider}:{meta.model}")
        return obj

    def persona_block(self) -> str:
        return data_block("persona", json.dumps({k: getattr(self.p, k) for k in PERSONA_FIELDS}, ensure_ascii=False))

    # -------------------------------------------------------------------- nodes
    async def _search_once(self, query: str):
        try:
            r = await self.sd.amazon_search(query, audit_id=self.audit_id, user_id=self.user_id)
        except ScrapingdogError as e:
            await self.emit("search", f"Amazon Search failed for “{query}”: {e}", {"error": str(e)})
            raise AgentFailed(f"Amazon Search failed: {e}")
        return r, search_results(r.data)

    async def n_search(self, st: State) -> State:
        r, results = await self._search_once(self.query)
        if not results:
            await self.emit("search", f"Searched Amazon.in for “{self.query}”: 0 products",
                            {"result_count": 0, "api_call_id": r.api_call_id})
            s = get_settings()
            system = QUERY_SYSTEM.format(max_words=s.agent_query_max_words, category=self.category.category,
                                         keywords=", ".join(self.category.seed_keywords))
            new: QueryOutput = await self.llm(system, self.persona_block() + "\n" + data_block("query_with_no_results", self.query),
                                              QueryOutput, max_tokens=800)
            problems = validate_query(new.query, category=self.category, brand_terms=brand_terms_for(self.seller))
            if problems or new.query.strip().lower() == self.query.strip().lower():
                raise AgentFailed(f"Amazon returned 0 products and the regenerated query was not usable "
                                  f"({'; '.join(problems) or 'same query'})")
            await self.emit("query_regenerated", f"0 results, so the buyer rephrased: “{self.query}” → “{new.query}”",
                            {"old_query": self.query, "new_query": new.query})
            self.query = new.query
            r, results = await self._search_once(self.query)
            if not results:
                await self.emit("search", f"Searched Amazon.in for “{self.query}”: 0 products",
                                {"result_count": 0, "api_call_id": r.api_call_id})
                raise AgentFailed("Amazon Search returned 0 products for the original and the regenerated query")
        for x in results:
            self.images.setdefault(x.asin, x.image)
        hit = next((x for x in results if x.asin == self.seller.asin), None)
        pos = hit.organic_position if hit else None
        where = (f"your product at organic #{pos}" if hit and pos else
                 "your product only as a sponsored result" if hit else "your product not in the results")
        await self.emit("search", f"Searched Amazon.in for “{self.query}”: {len(results)} products, {where}",
                        {"result_count": len(results), "discovered": bool(hit), "organic_position": pos,
                         "cached": r.cached, "api_call_id": r.api_call_id, "query": self.query,
                         "results": [{"asin": x.asin, "organic_position": x.organic_position, "sponsored": x.sponsored,
                                      "has_prime": x.has_prime, "price": x.price} for x in results]})
        return {"search": results, "discovered": hit is not None, "organic_position": pos}

    async def n_widen(self, st: State) -> State:
        """Use the audit's single shared Google Shopping result (waiting for it is Scrapingdog time)."""
        m = await asyncio.shield(self.market)  # shown once in the audit header, not per agent card
        return {"market": m if m is not None and m.kept_count >= 2 else None}

    async def n_shortlist(self, st: State) -> State:
        n = get_settings().agent_shortlist_max
        records = [compact_from_search(x).model_dump(exclude_none=True) for x in st["search"]]
        parts = [self.persona_block(), data_block("amazon_search_results", json.dumps(records, ensure_ascii=False))]
        m = st.get("market")
        if m:
            parts.append(data_block("market_price_range_inr", json.dumps(
                {"comparable_offers": m.kept_count, "min": m.min, "p25": m.p25, "median": m.median, "p75": m.p75,
                 "max": m.max}, ensure_ascii=False)))
        user = "\n".join(parts)
        system = SHORTLIST_SYSTEM.format(n=n)
        out: ShortlistOutput = await self.llm(system, user, ShortlistOutput)
        valid = {x.asin for x in st["search"]}
        unknown = [i.asin for i in out.shortlist if i.asin not in valid]
        reasked = False
        if unknown:
            reasked = True
            out = await self.llm(system, user + SHORTLIST_REASK.format(
                prev=out.model_dump_json(), bad=json.dumps(unknown)), ShortlistOutput)
        picked, seen, dropped = [], set(), []
        for item in out.shortlist:
            if item.asin in valid and item.asin not in seen:
                picked.append(item.model_dump())
                seen.add(item.asin)
            elif item.asin not in valid:
                dropped.append(item.asin)
        picked = picked[:n]
        if not picked:
            raise AgentFailed("after one re-ask the shortlist still named no product from the search results")
        msg = f"Shortlisted {len(picked)} of {len(st['search'])} within ₹{self.p.budget_inr:,} budget"
        if dropped:
            msg += f" ({len(dropped)} unknown product{'s' if len(dropped) > 1 else ''} dropped)"
        await self.emit("shortlist", msg, {"shortlist": picked, "reasked": reasked, "dropped_unknown": dropped})
        return {"shortlist": picked}

    async def n_inspect(self, st: State) -> State:
        k = get_settings().agent_inspect_max
        top = [x["asin"] for x in st["shortlist"][:k]]
        pos = {x.asin: x.organic_position for x in st["search"]}

        async def one(asin):
            if asin == self.seller.asin:
                return compact_from_snapshot(self.seller, pos.get(asin)), True
            snap, _checks, credits = await fetch_product(self.sd, asin, user_id=self.user_id, audit_id=self.audit_id)
            return compact_from_snapshot(snap, pos.get(asin)), credits == 0

        results = await asyncio.gather(*(one(a) for a in top), return_exceptions=True)
        recs, failed, cached = [], [], 0
        for asin, res in zip(top, results):
            if isinstance(res, Exception):
                failed.append({"asin": asin, "error": str(res)[:200]})
                continue
            rec, was_cached = res
            recs.append(rec)
            cached += was_cached
        if not recs:
            raise AgentFailed("could not open any shortlisted product page")
        msg = f"Opened {len(recs)} product pages" + (f" ({cached} already fetched)" if cached else "")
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

        bad = [q for v in check_quotes(out.per_candidate_reasons, recs).values() for q in v["unverified"]]
        reasked = False
        if bad:
            reasked = True
            retry: DecideOutput = await self.llm(
                DECIDE_SYSTEM, user + REASK.format(prev=out.model_dump_json(), bad=json.dumps(bad, ensure_ascii=False)),
                DecideOutput)
            if retry.pick_asin in recs:
                out = retry
        qc = check_quotes(out.per_candidate_reasons, recs)
        kept = [r for r in out.per_candidate_reasons if reason_ok(r, recs)]
        dropped = [r.model_dump() for r in out.per_candidate_reasons if not reason_ok(r, recs)]
        if not kept:
            raise AgentFailed("no reason survived quote verification (quoted values not found in the product data)")
        top3 = [a for a in dict.fromkeys([out.pick_asin, *out.top3]) if a in recs][:3]
        out = out.model_copy(update={"top3": top3})
        chosen = recs[out.pick_asin]
        who = "your product" if out.pick_asin == self.seller.asin else "a competitor"
        await self.emit("decide", f"Picked {who}: {short_title(chosen.title)} ({_inr(chosen.price)})", {
            "pick_asin": out.pick_asin, "top3": top3, "deciding_factor": out.deciding_factor, "quote_check": qc,
            "reasked": reasked, "dropped_reasons": dropped, "is_seller": out.pick_asin == self.seller.asin,
            "pick": {"asin": chosen.asin, "title": chosen.title, "price": chosen.price, "stars": chosen.stars,
                     "image": self.images.get(chosen.asin),
                     "reason": next((r.reason for r in kept if r.asin == out.pick_asin), None)}})
        return {"decision": out, "kept": kept}

    async def n_head_to_head(self, st: State) -> State:
        own_pick = st["decision"].pick_asin
        seller_rec = compact_from_snapshot(self.seller, None)
        allrecs = h2h_pair(st["inspected"], own_pick, seller_rec)
        user = "\n".join([self.persona_block(),
                          data_block("your_pick", json.dumps(allrecs[own_pick].model_dump(exclude_none=True), ensure_ascii=False)),
                          data_block("other_product", json.dumps(seller_rec.model_dump(exclude_none=True), ensure_ascii=False))])
        out: HeadToHeadOutput = await self.llm(H2H_SYSTEM, user, HeadToHeadOutput, max_tokens=2000)
        if out.pick_asin not in allrecs:
            await self.emit("head_to_head", f"Head-to-head answer named a product outside the comparison ({out.pick_asin}); ignored",
                            {"pick_asin": out.pick_asin})
            return {"h2h": None}
        bad = unverified_quotes(out.quoted_values, list(allrecs.values()))
        if bad or not out.quoted_values:
            retry: HeadToHeadOutput = await self.llm(
                H2H_SYSTEM, user + REASK.format(prev=out.model_dump_json(), bad=json.dumps(bad, ensure_ascii=False)),
                HeadToHeadOutput, max_tokens=2000)
            if retry.pick_asin in allrecs:
                out = retry
        ok = bool(out.quoted_values) and not unverified_quotes(out.quoted_values, list(allrecs.values()))
        won = out.pick_asin == self.seller.asin
        msg = (f"Head-to-head with your product: {'switched to yours' if won else 'kept ' + short_title(allrecs[own_pick].title, 50)}")
        if not ok:
            msg += " (reason dropped: its quotes were not in the product data)"
        await self.emit("head_to_head", msg, {
            "pick_asin": out.pick_asin, "compared_with": own_pick, "reason": out.reason if ok else None,
            "quoted_values": out.quoted_values if ok else [], "is_seller": won,
            "pick": {"asin": out.pick_asin, "title": allrecs[out.pick_asin].title,
                     "price": allrecs[out.pick_asin].price, "image": self.images.get(out.pick_asin)}})
        return {"h2h": out, "h2h_reason_ok": ok}

    # -------------------------------------------------------------------- graph
    def _build(self):
        g = StateGraph(State)
        for name, fn in (("search", self.n_search), ("widen", self.n_widen), ("shortlist", self.n_shortlist),
                         ("inspect", self.n_inspect), ("decide", self.n_decide), ("head_to_head", self.n_head_to_head)):
            g.add_node(name, fn)
        g.add_edge(START, "search")
        g.add_edge("search", "widen")
        g.add_edge("widen", "shortlist")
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
            per_candidate_reasons={r.asin: r.reason for r in st["kept"]},
            deciding_factor=d.deciding_factor, head_to_head_pick=h2h.pick_asin if h2h else None,
            phase="before", models_used=list(dict.fromkeys(self.models)),
        )
