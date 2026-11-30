"""Evidence table (pure code), verdict (LLM + faithfulness filter), Cherry Score, per-query outcomes."""
import json
import re
import statistics
from collections import Counter

from app.core.config import get_settings
from app.llm.router import LLMAllFailed, LLMRouter, data_block
from app.schemas.agent import AgentResult, Persona
from app.schemas.analysis import (
    DroppedReason,
    Evidence,
    EvidenceRow,
    QueryOutcome,
    RealAICheck,
    Reason,
    ScoreRates,
    Verdict,
    VerdictOutput,
)
from app.schemas.product import MarketContext, ProductSnapshot

# keys containing these words are catalogue/contact data, never product specs
NON_SPEC_PARTS = ("contact", "importer", "packer", "manufacturer", "asin", "rank", "review", "date first", "part number",
                  "model number", "generic name", "country of origin")


def is_spec_key(key: str) -> bool:
    k = key.lower().strip()
    return k not in NON_SPEC_KEYS and not any(p in k for p in NON_SPEC_PARTS)


# What each evidence row's counts count. A reason may only use its cited rows' units (plus "buyers").
ROW_UNITS = {'discovery': 'searches', 'price': 'products', 'rating': 'winners', 'reviews': 'winners', 'spec_coverage': 'winners', 'title': 'winners', 'images': 'winners', 'aplus': 'winners', 'amazons_choice': 'winners', 'prime': 'winners', 'ads': 'winners', 'market': 'products'}

# product_information keys that are catalogue/admin data, not product specs
NON_SPEC_KEYS = {
    "asin", "customer reviews", "best sellers rank", "manufacturer", "packer", "importer", "packer contact information",
    "manufacturer contact information", "country of origin", "date first available", "item part number",
    "part number", "model number", "model name", "brand", "brand name", "generic name", "net quantity",
    "number of items", "number of packs", "unit count", "included components", "item model number",
}
SPEC_RX = re.compile(r"\b\d+(?:\.\d+)?\s?(?:w|watt|watts|l|ltr|litre|litres|liter|ml|kg|g|jar|jars|inch|cm|mm|rpm|hp|v)\b", re.I)


def _f(x) -> int | float:
    v = round(float(x), 1)
    return int(v) if v == int(v) else v


def _pct(a: float, b: float) -> float:
    return _f((a - b) / b * 100) if b else 0.0


def build_evidence(*, seller: ProductSnapshot, category_words: list[str], personas: list[Persona],
                   results: dict[str, AgentResult], search_flags: dict[str, dict[str, dict]],
                   products: dict[str, ProductSnapshot], inspected: dict[str, list[str]],
                   market: MarketContext | None) -> list[EvidenceRow]:
    """All numbers come from stored API responses. `results` = completed agents only."""
    rows: list[EvidenceRow] = []
    n = len(results)
    pids = sorted(results)
    picks = {pid: r.pick_asin for pid, r in results.items() if r.pick_asin}
    comp_picks = {pid: a for pid, a in picks.items() if a != seller.asin and a in products}
    distinct_comp = sorted(set(comp_picks.values()))
    query_of = {p.persona_id: p.query for p in personas}

    # 1) discovery
    found = [pid for pid in pids if results[pid].discovered]
    positions = [results[pid].organic_position for pid in found if results[pid].organic_position]
    rows.append(EvidenceRow(
        key="discovery", signal="Found in the buyer's own Amazon search",
        seller_value=f"{len(found)} of {n} searches" + (f" (organic positions {', '.join(map(str, positions))})" if positions else ""),
        competitor_value=f"every pick came from the buyer's own search results",
        numbers=[len(found), n, *positions], agents=[p for p in pids if p not in found], fixable_by="listing",
        trail=[f"search:{p}" for p in pids]))

    # 2) price vs median of all inspected candidates
    cand = {a for lst in inspected.values() for a in lst} | {seller.asin}
    cprices = [products[a].price for a in cand if a in products and products[a].price]
    if seller.price and len(cprices) >= 2:
        med = int(statistics.median(cprices))
        diff = seller.price - med
        cheaper = [pid for pid, a in comp_picks.items() if (products[a].price or 10**9) < seller.price]
        rows.append(EvidenceRow(
            key="price", signal="Price vs median of all candidates the buyers opened",
            seller_value=f"₹{seller.price:,} ({'+' if diff >= 0 else ''}{_pct(seller.price, med)}% vs median)",
            competitor_value=f"median ₹{med:,} across {len(cprices)} products",
            numbers=[seller.price, med, abs(diff), _pct(seller.price, med), abs(_pct(seller.price, med)), len(cprices), len(cheaper)],
            agents=cheaper, fixable_by="business",
            trail=[f"product:{seller.asin}", *[f"product:{a}" for a in sorted(cand) if a != seller.asin]]))

    # 3) rating gap / 4) review gap (vs the products that won)
    if distinct_comp:
        ratings = [products[a].rating for a in distinct_comp if products[a].rating is not None]
        if seller.rating is not None and ratings:
            avg = _f(statistics.mean(ratings))
            higher = [pid for pid, a in comp_picks.items() if (products[a].rating or 0) > seller.rating]
            rows.append(EvidenceRow(
                key="rating", signal="Star rating vs the products buyers picked",
                seller_value=f"{seller.rating}★", competitor_value=f"average {avg}★ across {len(ratings)} picked products",
                numbers=[seller.rating, avg, _f(abs(avg - seller.rating)), len(ratings), len(higher)],
                agents=higher, fixable_by="business",
                trail=[f"product:{seller.asin}", *[f"product:{a}" for a in distinct_comp]]))
        reviews = [products[a].review_count for a in distinct_comp if products[a].review_count is not None]
        if seller.review_count is not None and reviews:
            med_r = int(statistics.median(reviews))
            more = [pid for pid, a in comp_picks.items() if (products[a].review_count or 0) > seller.review_count]
            rows.append(EvidenceRow(
                key="reviews", signal="Review count vs the products buyers picked",
                seller_value=f"{seller.review_count:,} reviews", competitor_value=f"median {med_r:,} reviews",
                numbers=[seller.review_count, med_r, abs(seller.review_count - med_r), len(reviews), len(more)],
                agents=more, fixable_by="business",
                trail=[f"product:{seller.asin}", *[f"product:{a}" for a in distinct_comp]]))

    # 5) spec coverage: attributes in >= 2 picked competitors but absent from the seller
    if distinct_comp:
        have = Counter()
        for a in distinct_comp:
            for k in products[a].product_information:
                if is_spec_key(k):
                    have[k] += 1
        seller_keys = {k.lower() for k in seller.product_information}
        min_share = get_settings().gap_spec_min_share
        kw = len(distinct_comp)
        missing = sorted([k for k, c in have.items() if c / kw >= min_share and k.lower() not in seller_keys],
                         key=lambda k: -have[k])
        if missing:
            rows.append(EvidenceRow(
                key="spec_coverage", signal="Specs listed by at least half of the winning products but missing from yours",
                seller_value=f"missing {len(missing)}: {', '.join(missing[:8])}",
                competitor_value="; ".join(f"{k}: {have[k]} of {len(distinct_comp)}" for k in missing[:8]),
                numbers=[len(missing), len(distinct_comp), *[have[k] for k in missing[:8]]],
                agents=sorted(comp_picks), fixable_by="listing",
                trail=[f"product:{seller.asin}", *[f"product:{a}" for a in distinct_comp]]))

    # 6) title clarity
    def title_flags(t: str) -> tuple[bool, bool, bool]:
        tl = t.lower()
        return (all(w in re.findall(r"[a-z0-9]+", tl) for w in category_words), bool(SPEC_RX.search(t)),
                bool(re.search(r"\bfor\s+\w+", tl)))
    sf = title_flags(seller.title)
    if distinct_comp:
        cf = [title_flags(products[a].title) for a in distinct_comp]
        k = len(cf)
        rows.append(EvidenceRow(
            key="title", signal="Title clarity (category word / key spec / use case)",
            seller_value=f"category word: {'yes' if sf[0] else 'no'}, key spec: {'yes' if sf[1] else 'no'}, use case: {'yes' if sf[2] else 'no'}; {len(seller.title)} chars",
            competitor_value=f"of {k} winners: category word {sum(c[0] for c in cf)}, key spec {sum(c[1] for c in cf)}, use case {sum(c[2] for c in cf)}",
            numbers=[len(seller.title), k, sum(c[0] for c in cf), sum(c[1] for c in cf), sum(c[2] for c in cf)],
            agents=sorted(comp_picks), fixable_by="listing",
            trail=[f"product:{seller.asin}", *[f"product:{a}" for a in distinct_comp]]))

        # 7) images, 8) A+, 9) Amazon's Choice
        imgs = [len(products[a].images) for a in distinct_comp]
        med_i = int(statistics.median(imgs))
        rows.append(EvidenceRow(
            key="images", signal="Image count", seller_value=f"{len(seller.images)} images",
            competitor_value=f"median {med_i} images across {k} winners", numbers=[len(seller.images), med_i, k],
            agents=sorted(comp_picks), fixable_by="listing",
            trail=[f"product:{seller.asin}", *[f"product:{a}" for a in distinct_comp]]))
        aplus = sum(products[a].has_aplus for a in distinct_comp)
        rows.append(EvidenceRow(
            key="aplus", signal="A+ content", seller_value="yes" if seller.has_aplus else "no",
            competitor_value=f"{aplus} of {k} winners", numbers=[aplus, k], agents=sorted(comp_picks),
            fixable_by="listing", trail=[f"product:{seller.asin}", *[f"product:{a}" for a in distinct_comp]]))
        ac = sum(products[a].badges.amazons_choice for a in distinct_comp)
        rows.append(EvidenceRow(
            key="amazons_choice", signal="Amazon's Choice badge",
            seller_value="yes" if seller.badges.amazons_choice else "no", competitor_value=f"{ac} of {k} winners",
            numbers=[ac, k], agents=sorted(comp_picks), fixable_by="business",
            trail=[f"product:{seller.asin}", *[f"product:{a}" for a in distinct_comp]]))

    # 10) Prime + 11) ads, from each agent's own search results
    prime_seen = [f[seller.asin]["has_prime"] for f in search_flags.values() if seller.asin in f]
    win_prime = [search_flags[pid][a]["has_prime"] for pid, a in comp_picks.items() if a in search_flags.get(pid, {})]
    if win_prime:
        rows.append(EvidenceRow(
            key="prime", signal="Prime badge in search results",
            seller_value=("yes" if any(prime_seen) else "no") if prime_seen else "not seen in any search",
            competitor_value=f"{sum(win_prime)} of {len(win_prime)} winning picks", numbers=[sum(win_prime), len(win_prime)],
            agents=sorted(comp_picks), fixable_by="business", trail=[f"search:{p}" for p in sorted(comp_picks)]))
    sponsored = [pid for pid, a in comp_picks.items() if search_flags.get(pid, {}).get(a, {}).get("sponsored")]
    if comp_picks:
        rows.append(EvidenceRow(
            key="ads", signal="Winning product was a sponsored (paid) result",
            seller_value="—", competitor_value=f"{len(sponsored)} of {len(comp_picks)} competitor picks were sponsored",
            numbers=[len(sponsored), len(comp_picks)], agents=sponsored, fixable_by="ads",
            trail=[f"search:{p}" for p in sorted(comp_picks)]))

    # 12) market price (shared Google Shopping, filtered)
    if market and market.kept_count >= 2 and seller.price:
        rows.append(EvidenceRow(
            key="market", signal="Price vs comparable Google Shopping offers",
            seller_value=f"₹{seller.price:,}", competitor_value=f"₹{market.min:,}–₹{market.max:,}, median ₹{market.median:,} ({market.kept_count} offers)",
            numbers=[seller.price, market.min, market.max, market.median, market.kept_count, _pct(seller.price, market.median),
                     abs(_pct(seller.price, market.median))],
            agents=[], fixable_by="business", trail=["market"]))
    for r in rows:
        r.unit = ROW_UNITS.get(r.key)
    mark_seller_behind(rows, seller=seller, results=results, products=products, comp=distinct_comp)
    return rows


def mark_seller_behind(rows: list[EvidenceRow], *, seller: ProductSnapshot, results: dict[str, AgentResult],
                       products: dict[str, ProductSnapshot], comp: list[str]) -> None:
    """seller_behind=True only past the minimum gaps in config (pure code on the row's own data)."""
    s = get_settings()
    maj = s.gap_majority_share
    k = len(comp)
    for r in rows:
        if r.key == "price":
            r.seller_behind = r.numbers[3] > s.gap_price_pct  # % above the candidates' median
        elif r.key == "rating":
            r.seller_behind = (r.numbers[1] - r.numbers[0]) >= s.gap_rating - 1e-9
        elif r.key == "reviews":
            r.seller_behind = r.numbers[0] < s.gap_reviews_share * r.numbers[1]
        elif r.key == "spec_coverage":
            r.seller_behind = r.numbers[0] > 0  # rows only list specs stated by >= gap_spec_min_share of winners
        elif r.key == "discovery":
            r.seller_behind = (r.numbers[0] / r.numbers[1]) < maj if r.numbers[1] else False
        elif r.key == "title" and k:
            sf = [v.strip() for v in r.seller_value.split(";")[0].split(",")]
            seller_has = [x.endswith("yes") for x in sf]
            r.seller_behind = any((not has) and (r.numbers[2 + i] / k) > maj for i, has in enumerate(seller_has))
        elif r.key == "images" and k:
            r.seller_behind = r.numbers[0] < r.numbers[1]
        elif r.key == "aplus" and k:
            r.seller_behind = (not seller.has_aplus) and (r.numbers[0] / k) > maj
        elif r.key == "amazons_choice" and k:
            r.seller_behind = (not seller.badges.amazons_choice) and (r.numbers[0] / k) > maj
        elif r.key == "prime" and r.numbers[1]:
            r.seller_behind = r.seller_value != "yes" and (r.numbers[0] / r.numbers[1]) > maj
        elif r.key == "ads" and r.numbers[1]:
            r.seller_behind = (r.numbers[0] / r.numbers[1]) > maj
        elif r.key == "market":
            r.seller_behind = r.numbers[5] > s.gap_price_pct
        else:
            r.seller_behind = False


NO_WEAKNESS = "No clear listing weakness found; buyers chose competitors on brand or preference."


# ------------------------------------------------------------------------- verdict
VERDICT_SYSTEM = (
    "You explain why AI shopping agents did not pick the seller's Amazon.in product. Using ONLY the evidence "
    "table and the agents' own reasons, return the top 3 loss reasons (fewer if the evidence supports fewer). "
    "Each reason: one plain sentence addressed to the seller as 'your product' (never 'our'). Every phrase must "
    "map to a cited evidence row: compare only the quantities in the rows you cite, and copy every number exactly "
    "from those rows. State amounts as counts from the evidence (e.g. 'in 2 of 8 searches') and keep the row's own "
    "unit words (searches, buyers, winners, products, reviews, images); never use vague "
    "quantities such as all, always, every, most, many, never, none, usually, often, several, significantly or "
    "much. agents_affected: persona ids from the data. evidence_keys: keys of the rows that prove it. "
    "fixable_by: listing, business or ads (use the row's value). confidence: 0-1. Never invent specs, numbers "
    "or competitors."
)
# quantities that sound measured but are not: rejected unless replaced by a computed count
VAGUE_RX = re.compile(r"\b(all|always|every|everyone|everything|everywhere|most|mostly|majority|many|never|none|"
                      r"nobody|nothing|usually|often|typically|generally|frequently|consistently|rarely|seldom|few|"
                      r"several|numerous|widely|significantly|substantially|considerably|much|far|lots?)\b", re.I)
NUM_RX = re.compile(r"(?<![\w.])[-+]?\d[\d,]*(?:\.\d+)?")


def numbers_in(text: str) -> list[float]:
    out = []
    for m in NUM_RX.findall(text):
        try:
            out.append(float(m.replace(",", "")))
        except ValueError:
            pass
    return out


def faithful(reason_text: str, allowed: set[float]) -> list[float]:
    """Numbers in the reason that are NOT in the evidence (empty list = faithful)."""
    return [x for x in numbers_in(reason_text) if round(abs(x), 1) not in allowed]


UNIT_RX = re.compile(r"\b\d[\d,]*(?:\.\d+)?\s+(?:of\s+\d[\d,]*\s+)?(?:(winning|picked|competitor|competing|other|top)\s+)?"
                     r"(products?|searches|search|buyers?|agents?|shoppers?|winners?|competitors?|picks?)\b", re.I)


def units_in(text: str) -> set[str]:
    """Unit words attached to counts ("3 of 5 winning products" -> winners, "2 of 8 searches" -> searches)."""
    out = set()
    for qual, noun in UNIT_RX.findall(text):
        n = noun.lower()
        if qual or n.startswith(("winner", "competitor", "pick")):
            out.add("winners")
        elif n.startswith("search"):
            out.add("searches")
        elif n.startswith(("buyer", "agent", "shopper")):
            out.add("buyers")
        else:
            out.add("products")
    return out


def reason_problem(text: str, cited: list[EvidenceRow], n_agents: int) -> str | None:
    """Why a reason is not faithful (None = OK). Numbers must exist in the CITED rows (or be an agent count from
    them / the number of agents); vague quantities are rejected; unit words must match the cited rows' units."""
    vague = sorted({m.group(0).lower() for m in VAGUE_RX.finditer(text)})
    if vague:
        return f"vague comparison {vague} instead of a computed count"
    allowed_units = {r.unit for r in cited if r.unit} | {"buyers"}
    wrong = sorted(units_in(text) - allowed_units) if any(r.unit for r in cited) else []
    if wrong:
        return f"unit {wrong} does not match the cited row unit {sorted(allowed_units - {'buyers'})}"
    allowed = {round(abs(float(x)), 1) for r in cited for x in r.numbers} | {float(n_agents)}
    allowed |= {float(len(r.agents)) for r in cited}
    bad = faithful(text, allowed)
    if bad:
        return f"cites numbers not in the cited evidence rows: {bad}"
    return None


async def build_verdict(router: LLMRouter, rows: list[EvidenceRow], results: dict[str, AgentResult],
                        *, audit_id: str, user_id: str) -> Verdict:
    behind = [r for r in rows if r.seller_behind]
    if not behind:
        return Verdict(evidence_table=rows, summary=NO_WEAKNESS)
    keyed = {r.key: r for r in behind}  # the verdict may cite ONLY seller_behind rows
    n = len(results)
    agent_view = [{"persona_id": pid, "pick_asin": r.pick_asin, "discovered": r.discovered, "deciding_factor": r.deciding_factor,
                   "reasons": r.per_candidate_reasons} for pid, r in sorted(results.items())]
    user = "\n".join([data_block("evidence_table", json.dumps([r.model_dump() for r in behind], ensure_ascii=False)),
                      data_block("agent_results", json.dumps(agent_view, ensure_ascii=False))])

    def judge(reasons) -> tuple[list[Reason], list[DroppedReason]]:
        kept, dropped = [], []
        for vr in reasons:
            keys = [k for k in vr.evidence_keys if k in keyed]
            if not keys:
                dropped.append(DroppedReason(reason=vr.reason, why="cites no evidence row where the seller is behind"))
                continue
            problem = reason_problem(vr.reason, [keyed[k] for k in keys], n)
            if problem:
                dropped.append(DroppedReason(reason=vr.reason, why=problem))
                continue
            kept.append(Reason(reason=vr.reason, agents_affected=[a for a in vr.agents_affected if a in results],
                               evidence=[Evidence(label=keyed[k].signal, value=f"{keyed[k].seller_value} vs {keyed[k].competitor_value}",
                                                  source=k) for k in keys],
                               fixable_by=keyed[keys[0]].fixable_by if vr.fixable_by not in {keyed[k].fixable_by for k in keys}
                               else vr.fixable_by,
                               confidence=max(0.0, min(1.0, vr.confidence))))
        return kept, dropped

    try:
        out, _ = await router.run_structured("verdict", VERDICT_SYSTEM, user, VerdictOutput, max_output_tokens=4000,
                                             temperature=0.2, audit_id=audit_id, user_id=user_id)
    except LLMAllFailed as e:
        return Verdict(evidence_table=rows, error=f"verdict model unavailable: {e}")
    kept, dropped = judge(out.reasons)
    if dropped and len(kept) < 3:  # one re-ask for the rejected reasons, with the exact problems
        fix_user = user + "\n\nThese reasons were rejected; rewrite them so every phrase maps to a cited row, every " \
            "amount is a count from the evidence (N of M) and every count uses the row's `unit` word:\n" + json.dumps([d.model_dump() for d in dropped], ensure_ascii=False)
        try:
            out2, _ = await router.run_structured("verdict", VERDICT_SYSTEM, fix_user, VerdictOutput, max_output_tokens=4000,
                                                  temperature=0.2, audit_id=audit_id, user_id=user_id)
            kept2, dropped2 = judge(out2.reasons)
            seen = {k.reason for k in kept}
            kept += [k for k in kept2 if k.reason not in seen]
            dropped += dropped2
        except LLMAllFailed:
            pass
    return Verdict(evidence_table=rows, reasons=kept[:3], dropped_reasons=dropped,
                   summary=None if kept else NO_WEAKNESS)


# --------------------------------------------------------------------------- score
def compute_score(seller_asin: str, results: dict[str, AgentResult], checks: list[RealAICheck]) -> ScoreRates:
    s = get_settings()
    n = len(results)
    d = sum(r.discovered for r in results.values())
    sh = sum(seller_asin in r.top3 for r in results.values())
    p = sum(r.pick_asin == seller_asin for r in results.values())
    answers = len(checks)
    mentions = sum(c.mentioned for c in checks)
    brand_only = sum(c.brand_mentioned and not c.mentioned for c in checks)
    D, S, P = (d / n, sh / n, p / n) if n else (0.0, 0.0, 0.0)
    R = mentions / answers if answers else 0.0
    score = 100 * (s.weight_discovery * D + s.weight_shortlist * S + s.weight_pick * P + s.weight_real_ai * R)
    return ScoreRates(discovery=round(D, 4), shortlist=round(S, 4), pick=round(P, 4), real_ai=round(R, 4),
                      cherry_score=round(score, 1), n_agents=n, discovered_n=d, shortlisted_n=sh, picked_n=p,
                      real_ai_mentions=mentions, real_ai_answers=answers, real_ai_brand_only=brand_only,
                      weights={"discovery": s.weight_discovery, "shortlist": s.weight_shortlist,
                               "pick": s.weight_pick, "real_ai": s.weight_real_ai})


def per_query(seller_asin: str, personas: list[Persona], results: dict[str, AgentResult],
              queries_used: dict[str, str]) -> list[QueryOutcome]:
    out = []
    for p in personas:
        r = results.get(p.persona_id)
        q = queries_used.get(p.persona_id, p.query)
        if r is None:
            out.append(QueryOutcome(persona_id=p.persona_id, query=q, outcome="failed"))
            continue
        outcome = "won" if r.pick_asin == seller_asin else "lost" if r.discovered else "not_found"
        out.append(QueryOutcome(persona_id=p.persona_id, query=q, outcome=outcome, pick_asin=r.pick_asin,
                                organic_position=r.organic_position, head_to_head_pick=r.head_to_head_pick))
    return out
