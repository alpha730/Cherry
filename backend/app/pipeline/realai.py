"""Real-AI checks: what Google AI Mode (and ChatGPT, when Scrapingdog returns answers) say for the
persona queries. ChatGPT is probed once per audit (no retries); only if it answers are the other
queries sent. R is computed over the answers actually received."""
import asyncio
import json
import re
from collections.abc import Awaitable, Callable

from app.llm.router import LLMAllFailed, LLMRouter, data_block
from app.pipeline.mention import detect
from app.schemas.agent import Persona
from app.schemas.analysis import AIReference, EngineStatus, MentionOutput, RealAICheck
from app.schemas.product import ProductSnapshot
from app.scrapingdog.client import ScrapingdogClient, ScrapingdogError

Step = Callable[[str, dict], Awaitable[None]]

MENTION_SYSTEM = (
    "Decide whether the AI answer recommends or names the seller's specific product. Brand-only mentions of a "
    "different model do not count. quote: copy the exact sentence from the answer that names it, or an empty "
    "string if not mentioned."
)


def ai_mode_answer(raw: dict) -> tuple[str, list[AIReference], list[str]]:
    blocks = raw.get("text_blocks") or []
    text = raw.get("markdown") or "\n".join(b.get("snippet", "") for b in blocks if b.get("snippet"))
    refs = [AIReference(title=r.get("title"), link=r.get("link"), source=r.get("source"))
            for r in raw.get("references") or []]
    links = [r.link for r in refs if r.link]
    for b in blocks:
        for key in ("citation_links", "links"):
            for c in b.get(key) or []:
                if c.get("link"):
                    links.append(c["link"])
                if c.get("title"):
                    links.append(c["title"])
        ip = b.get("inline_product") or {}
        if ip.get("title"):
            links.append(ip["title"])
    for sp in raw.get("shopping_results") or []:
        if sp.get("title"):
            links.append(sp["title"])
    return text, refs, links


def chatgpt_answer(raw: dict) -> str:
    parts = []
    for msg in raw.get("conversation") or []:
        if msg.get("role") != "assistant":
            continue
        content = msg.get("content")
        if isinstance(content, str):
            parts.append(content)
            continue
        for block in content or []:
            if block.get("text"):
                parts.append(block["text"])
            for item in block.get("items") or []:
                parts.append(item if isinstance(item, str) else json.dumps(item, ensure_ascii=False))
    return "\n".join(parts) or (raw.get("markdown") or "")


class RealAIRunner:
    def __init__(self, *, sd: ScrapingdogClient, router: LLMRouter, snap: ProductSnapshot, brand_terms: list[str],
                 category_words: list[str], audit_id: str, user_id: str, step: Step,
                 reference_titles: list[str] | None = None, use_cache: bool = True,
                 cache_max_age_h: float | None = None) -> None:
        self.sd, self.router, self.snap = sd, router, snap
        self.brand_terms, self.category_words = brand_terms, category_words
        self.audit_id, self.user_id, self.step = audit_id, user_id, step
        self.reference_titles = reference_titles or []
        self.use_cache = use_cache
        self.cache_max_age_h = cache_max_age_h  # watchdog: reuse answers only if fetched in the last ~20 h

    async def _classify(self, check: RealAICheck, links: list[str]) -> RealAICheck:
        res = detect(check.answer, links, self.snap, brand_terms=self.brand_terms, category_words=self.category_words,
                     reference_titles=self.reference_titles)
        if res.method in ("exact", "brand_model"):
            return check.model_copy(update={"mentioned": True, "brand_mentioned": True, "match_method": res.method,
                                            "matched_text": res.matched_text, "fuzzy_score": res.score})
        if res.method == "brand_only":
            return check.model_copy(update={"mentioned": False, "brand_mentioned": True, "match_method": "none",
                                            "matched_text": res.matched_text, "fuzzy_score": res.score})
        if res.method == "none":
            return check.model_copy(update={"mentioned": False, "match_method": "none", "fuzzy_score": res.score})
        # ambiguous: brand + some model words -> one LLM confirmation; its quote must be in the answer
        user = "\n".join([data_block("seller_product", f"{self.snap.title} (ASIN {self.snap.asin})"),
                          data_block("ai_answer", check.answer[:6000])])
        ok, quote = False, None
        try:
            out, _ = await self.router.run_structured("mention_check", MENTION_SYSTEM, user, MentionOutput,
                                                      max_output_tokens=800, temperature=0.0,
                                                      audit_id=self.audit_id, user_id=self.user_id)
            quote = out.quote
            norm = lambda x: re.sub(r"[^a-z0-9]+", " ", x.lower()).strip()  # noqa: E731
            ok = bool(out.mentioned and out.quote and norm(out.quote)[:40] in norm(check.answer))
        except LLMAllFailed:
            ok = False
        return check.model_copy(update={"mentioned": ok, "brand_mentioned": True, "match_method": "llm" if ok else "none",
                                        "matched_text": quote if ok else res.matched_text, "fuzzy_score": res.score})

    async def ai_mode(self, p: Persona) -> RealAICheck | str:
        try:
            r = await self.sd.google_ai_mode(p.query, audit_id=self.audit_id, user_id=self.user_id, use_cache=self.use_cache,
                                             cache_max_age_h=self.cache_max_age_h)
        except ScrapingdogError as e:
            return str(e)
        text, refs, links = ai_mode_answer(r.data)
        if not text.strip():
            return "AI Mode returned no answer text"
        c = RealAICheck(persona_id=p.persona_id, engine="ai_mode", query=p.query, mentioned=False,
                        match_method="none", answer=text, references=refs, api_call_id=r.api_call_id)
        return await self._classify(c, links)

    async def chatgpt(self, p: Persona, *, retries: int | None = None) -> RealAICheck | str:
        prompt = f"{p.query} — I am shopping in India, my budget is ₹{p.budget_inr:,}. Give prices in ₹."
        try:
            r = await self.sd.call("chatgpt", {"prompt": prompt}, audit_id=self.audit_id, user_id=self.user_id,
                                   use_cache=self.use_cache, cache_max_age_h=self.cache_max_age_h,
                                   max_retries=retries)
        except ScrapingdogError as e:
            return str(e)
        text = chatgpt_answer(r.data)
        if not text.strip():
            return "ChatGPT returned an empty answer"
        c = RealAICheck(persona_id=p.persona_id, engine="chatgpt", query=p.query, mentioned=False,
                        match_method="none", answer=text, api_call_id=r.api_call_id)
        return await self._classify(c, [])

    @staticmethod
    def select(personas: list[Persona], n: int) -> list[Persona]:
        """n queries: held-out first half, train the rest (default 4 -> 2 train + 2 held-out)."""
        if n >= len(personas):
            return list(personas)
        held = [p for p in personas if p.split == "held_out"][: n // 2]
        train = [p for p in personas if p.split == "train"][: n - len(held)]
        return sorted(train + held, key=lambda p: p.persona_id)

    async def run(self, personas: list[Persona]) -> tuple[list[RealAICheck], list[EngineStatus]]:
        from app.core.config import get_settings
        personas = self.select(personas, get_settings().real_ai_queries)
        await self.step(f"Asking real AI {len(personas)} of the buyer queries "
                        f"({sum(p.split == 'held_out' for p in personas)} held-out)",
                        {"persona_ids": [p.persona_id for p in personas]})
        ai_task = asyncio.gather(*(self.ai_mode(p) for p in personas))
        # ChatGPT: one probe without retries; fan out only if it answers
        probe = await self.chatgpt(personas[0], retries=0)
        if isinstance(probe, str):
            gpt_results: list[RealAICheck | str] = [probe]
            await self.step(f"ChatGPT check unavailable: {probe}", {"engine": "chatgpt", "error": probe})
        else:
            rest = await asyncio.gather(*(self.chatgpt(p) for p in personas[1:]))
            gpt_results = [probe, *rest]
        ai_results = await ai_task
        checks = [x for x in [*ai_results, *gpt_results] if isinstance(x, RealAICheck)]
        ai_errors = [x for x in ai_results if isinstance(x, str)]
        gpt_errors = [x for x in gpt_results if isinstance(x, str)]
        n_ai = sum(1 for c in checks if c.engine == "ai_mode")
        n_gpt = sum(1 for c in checks if c.engine == "chatgpt")
        engines = [
            EngineStatus(engine="ai_mode", available=n_ai > 0, answered=n_ai,
                         error=ai_errors[0] if ai_errors else None),
            EngineStatus(engine="chatgpt", available=n_gpt > 0, answered=n_gpt,
                         error=gpt_errors[0] if gpt_errors else None),
        ]
        return checks, engines
