"""Category helper + persona builder (8 personas, validated in code, regenerate once)."""
import json
import random
import re

from app.core.config import get_settings
from app.llm.router import LLMMeta, LLMRouter, OnSwitch, data_block
from app.schemas.agent import CategoryOutput, Persona, PersonaDraft, PersonaSetOutput
from app.schemas.product import ProductSnapshot

N_PERSONAS = 8
N_HELD_OUT = 2


class PersonaError(RuntimeError):
    pass


CATEGORY_SYSTEM = (
    "You classify an Amazon.in product. Return a short generic category name a shopper would type "
    "(e.g. 'mixer grinder', not a brand) and 3 generic seed keywords shoppers use for this category. "
    "Never include the brand or model name."
)


async def category_for(router: LLMRouter, snap: ProductSnapshot, *, audit_id: str, user_id: str,
                       on_switch: OnSwitch | None = None) -> tuple[CategoryOutput, LLMMeta]:
    user = "\n".join([
        data_block("title", snap.title),
        data_block("amazon_category_path", snap.product_category or ""),
        data_block("bullets", "\n".join(snap.bullets[:5])),
    ])
    return await router.run_structured("category", CATEGORY_SYSTEM, user, CategoryOutput, max_output_tokens=1500,
                                       temperature=0.2, audit_id=audit_id, user_id=user_id, on_switch=on_switch)


PERSONA_SYSTEM = """You create {n} realistic Indian online shoppers who would search Amazon.in for this category.
Rules:
- Exactly {n} personas. Vary them on budget, top priority, expertise and query style.
- budget_inr must be between {lo} and {hi} (inclusive). Use at least 4 different budgets.
- query_style: use all three of short_keyword, natural_sentence, hinglish across the set (natural sentences stay short).
- query: what this person would actually type into Amazon.in search, at most {max_words} words. It MUST contain the category word(s) "{category}" or one of: {keywords}. Never include any brand name.{lang_rule}
- The first three words of every query must differ from every other query.
- priorities and deal_breakers: 2-4 short items each, concrete (e.g. "at least 4 stars", "3 jars", "2-year warranty").
- city_tier: "Tier 1", "Tier 2" or "Tier 3". age_band like "25-34".
Base everything on the category only; the seller's product details are given for context and must not leak into queries."""

LANG_RULES = {
    "english": " Queries in English only (the hinglish style may still use Roman-script Hindi words sparingly).",
    "hinglish": " Prefer Hinglish (Roman-script Hindi mixed with English) for most queries.",
    "mixed": "",
}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s.lower())).strip()


def validate(drafts: list[PersonaDraft], *, lo: int, hi: int, category: CategoryOutput,
             brand_terms: list[str]) -> list[str]:
    errors: list[str] = []
    if len(drafts) != N_PERSONAS:
        errors.append(f"expected {N_PERSONAS} personas, got {len(drafts)}")
    seen_starts: dict[str, int] = {}
    cat_tokens = {t for t in _norm(category.category + " " + " ".join(category.seed_keywords)).split() if len(t) > 2}
    for i, p in enumerate(drafts, 1):
        if not lo <= p.budget_inr <= hi:
            errors.append(f"persona {i}: budget {p.budget_inr} outside ₹{lo}-₹{hi}")
        q = _norm(p.query)
        max_words = get_settings().agent_query_max_words
        if len(q.split()) > max_words:
            errors.append(f"persona {i}: query has {len(q.split())} words (max {max_words})")
        start = " ".join(q.split()[:3])
        if start in seen_starts:
            errors.append(f"persona {i}: query starts like persona {seen_starts[start]} ('{start}')")
        seen_starts.setdefault(start, i)
        for b in brand_terms:
            if b and re.search(rf"\b{re.escape(b)}\b", q):
                errors.append(f"persona {i}: query contains the brand '{b}'")
        if not cat_tokens & set(q.split()):
            errors.append(f"persona {i}: query does not mention the category ({category.category})")
    if len({p.query_style for p in drafts}) < 2:
        errors.append("query styles do not vary")
    if len({p.budget_inr for p in drafts}) < 3:
        errors.append("budgets do not vary enough")
    return errors


def validate_query(query: str, *, category: CategoryOutput, brand_terms: list[str]) -> list[str]:
    """Checks for a single (regenerated) query: word limit, category word, no brand."""
    q = _norm(query)
    problems = []
    max_words = get_settings().agent_query_max_words
    if not q:
        problems.append("empty query")
    if len(q.split()) > max_words:
        problems.append(f"{len(q.split())} words (max {max_words})")
    cat_tokens = {t for t in _norm(category.category + " " + " ".join(category.seed_keywords)).split() if len(t) > 2}
    if not cat_tokens & set(q.split()):
        problems.append("does not mention the category")
    for b in brand_terms:
        if b and re.search(rf"\b{re.escape(b)}\b", q):
            problems.append(f"contains the brand '{b}'")
    return problems


def brand_terms_for(snap: ProductSnapshot) -> list[str]:
    terms = []
    for b in (snap.brand, snap.brand_store):
        if b:
            terms.append(_norm(b).replace(" store", "").strip())
    return [t for t in dict.fromkeys(terms) if len(t) >= 2]


async def build_personas(router: LLMRouter, snap: ProductSnapshot, category: CategoryOutput, *, lo: int, hi: int,
                         query_language: str, target_buyer: str | None, usp: str | None, audit_id: str,
                         user_id: str, on_switch: OnSwitch | None = None) -> tuple[list[Persona], list[LLMMeta]]:
    system = PERSONA_SYSTEM.format(n=N_PERSONAS, lo=lo, hi=hi, category=category.category,
                                   max_words=get_settings().agent_query_max_words,
                                   keywords=", ".join(category.seed_keywords),
                                   lang_rule=LANG_RULES.get(query_language, ""))
    parts = [
        data_block("category", json.dumps(category.model_dump(), ensure_ascii=False)),
        data_block("product_title", snap.title),
        data_block("price_band_inr", f"{lo}-{hi}"),
    ]
    if target_buyer:
        parts.append(data_block("seller_target_buyer", target_buyer))
    user = "\n".join(parts)
    brands = brand_terms_for(snap)
    metas: list[LLMMeta] = []
    errors: list[str] = []
    for attempt in (1, 2):
        prompt = user if attempt == 1 else user + "\n\nYour previous set failed these checks; fix them all:\n- " + "\n- ".join(errors)
        out, meta = await router.run_structured("persona", system, prompt, PersonaSetOutput, max_output_tokens=6000,
                                                temperature=0.8, audit_id=audit_id, user_id=user_id, on_switch=on_switch)
        metas.append(meta)
        drafts = out.personas[:N_PERSONAS]  # extra personas beyond 8 are ignored, never padded
        errors = validate(drafts, lo=lo, hi=hi, category=category, brand_terms=brands)
        if not errors:
            held = set(random.Random(audit_id).sample(range(N_PERSONAS), N_HELD_OUT))
            return [Persona(persona_id=f"p{i + 1}", split="held_out" if i in held else "train", **d.model_dump())
                    for i, d in enumerate(drafts)], metas
    raise PersonaError("Persona set failed validation twice: " + "; ".join(errors[:6]))


def default_price_band(prices: list[int]) -> tuple[int, int] | None:
    """Band from real search prices when the seller gave none: min..max of organic result prices."""
    prices = sorted(p for p in prices if p and p > 0)
    if len(prices) < 3:
        return None
    return prices[0], prices[-1]


def settings_shortlist_max() -> int:
    return get_settings().agent_shortlist_max
