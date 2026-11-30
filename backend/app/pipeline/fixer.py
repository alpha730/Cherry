"""Phase 3: fix + proof.

1. Fixer (route `fixer`) rewrites title, bullets, missing attributes, search terms.
2. Attribute values are kept only if they literally occur in the claimed source (product data or USP).
3. Claim verifier (route `claim_verifier`, a different provider) maps every claim to a source + quote;
   code checks the quote really exists there. Unsupported claims are removed -> `removed_claims`.
4. Banned-words check in code: competitor brand names, superlatives/rankings, health/medical/safety claims.
5. Advice cards for business/ads causes are written in code from the seller_behind evidence rows.
6. Re-run: each completed agent decides between its OWN real top 3 (exactly as fetched) and the seller's
   listing, twice with an identical setup -- once with the FIXED listing, once with the ORIGINAL (control).
   S and P are recomputed from those decisions; D and R stay live (they only change after publishing).
"""
import asyncio
import json
import logging
import re
from collections import Counter
from datetime import UTC, datetime

from app.core.config import get_settings, route_for_buyer_agent
from app.core.supabase import get_service_client
from app.guidelines.retrieve import Retrieval, retrieve
from app.guidelines.rules import enforce, violations
from app.llm.router import Cooldown, LLMAllFailed, LLMRouter, data_block, get_router
from app.pipeline import events
from app.pipeline.scoring import is_spec_key
from app.schemas.agent import AgentResult, DecideOutput, Persona
from app.pipeline.questions import answer_text, merge_questions, question_id_for_spec
from app.schemas.analysis import (
    SellerAnswer,
    AdviceCard,
    Claim,
    ErrorDetail,
    EvidenceRow,
    FixAttribute,
    FixChange,
    FixerOutput,
    FixResult,
    GuidelinesUsed,
    Headline,
    ListingFix,
    QueryOutcome,
    Reason,
    RemovedClaim,
    RerunDecision,
    RuleCitationLLM,
    RuleFix,
    ScoreRates,
    SearchMatch,
    SplitRates,
    VerifierOutput,
)
from app.schemas.product import CompactRecord, ProductSnapshot
from app.scrapingdog.normalize import compact_from_snapshot

log = logging.getLogger(__name__)

SUPERLATIVES = re.compile(r"\b(best|no\.?\s?1|number\s+one|#\s?1|top[\s-]?rated|top[\s-]?seller|best[\s-]?seller|"
                          r"rank(?:ed|ing)?|unbeatable|world[\s-]?class|india'?s\s+(?:favourite|favorite|most))\b", re.I)
# health / medical / safety CLAIMS (a feature name such as "safety lock" is product data, not a claim)
HEALTH = re.compile(r"\b(cure[sd]?|heal(?:s|ing)?|medical|medicinal|doctor[\s-]?(?:approved|recommended)|clinical(?:ly)?|"
                    r"immunity|disease|germ[\s-]?free|kills?\s+(?:\d+%\s+of\s+)?germs|bacteria|anti[\s-]?bacterial|"
                    r"100\s?%\s+safe|completely\s+safe|totally\s+safe|safest|safe\s+for\s+(?:kids|children|babies|health)|"
                    r"non[\s-]?toxic|health(?:y|ier)\s+(?:food|cooking|life|living))\b", re.I)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def contains(hay: str, needle: str) -> bool:
    n = _norm(needle)
    return bool(n) and n in _norm(hay)


# --------------------------------------------------------------------------- prompts
FIXER_SYSTEM = """You rewrite an Amazon.in listing so AI shopping agents understand and choose it.
Return:
- title: category word + key spec + main use case, in the order buyers search; max 200 characters.
- bullets: exactly 5; each starts with the buyer benefit, then the spec that proves it.
- attributes: ONLY for the missing spec names given; value must be copied from the product data or the seller's
  USP, with source = "product_information:<key>", "bullets", "title", "description" or "usp". If unknown, do not
  add it; put a question in questions_for_seller instead. Never guess a value.
- search_terms: short phrases taken from the buyer queries the product lost.
- questions_for_seller: what you need the seller to confirm.
Hard rules: use only facts from the product data and the USP; no competitor brand names; no "best", "No. 1",
"#1", rankings or awards; no health, medical or safety claims -- do not use the words risk, risks, hazard, safe,
safety, protect, protection, guarantee or guaranteed unless that exact phrase is already in the product data (e.g. a
"Safety Lock" feature).
- missed_search_key_terms: buyer searches that did not find this product. Cover those key terms in the title or
  search_terms ONLY where they are true for this product (supported by the product data or USP). The winners' titles/bullets are for structure
reference only: never copy their text or claims.
- amazon_rules: official Amazon listing rules, each with an "id". Follow them. In rule_citations give one entry per
  change you made ("title", "bullet:1".."bullet:5", "search_terms") with the IDs of the rules that change follows;
  use only IDs from amazon_rules, and [] when no rule applies. Never break a rule (length limits, no ALL CAPS, no
  promotional words). If amazon_rules is empty, return rule_citations = []."""

VERIFIER_SYSTEM = """Split the rewritten title and each bullet into atomic factual claims (a spec, a number, a
feature, a material, a use case, an included item). For each claim give: location ("title" or "bullet:<i>"),
the claim text exactly as written in the rewrite, the source that supports it ("title", "bullets",
"product_information", "description" or "usp", or "none"), and quote = the exact supporting words copied from
that source ("" if none). Generic benefit wording without a fact is not a claim."""

RERUN_SYSTEM = (
    "You are the Indian online shopper described in the persona. These are the products you are choosing between "
    "(your own shortlist plus one more). Decide which ONE to buy. pick_asin must be one of the candidates. top3: up "
    "to 3 candidate ASINs, best first, starting with your pick. per_candidate_reasons: one entry per candidate, "
    "quoted_values copied exactly from that candidate's record. deciding_factor: one sentence."
)


# banned words (decision list); allowed only as an exact feature name already in the seller's data ("Safety Lock")
SAFETY = re.compile(r"\b(risks?|hazard|safe|safety|protect|protection|guarantee|guaranteed)\b(?=(\s+\w+)?)", re.I)


def advice_cards(rows: list[EvidenceRow]) -> list[AdviceCard]:
    """Business/ads causes -> advice, written from the evidence rows only (the fixer never changes price)."""
    out = []
    for r in rows:
        if not r.seller_behind or r.fixable_by == "listing":
            continue
        title = {
            "price": "Your price is above what buyers compared",
            "market": "Your price is above comparable offers on Google Shopping",
            "rating": "Your rating trails the products buyers picked",
            "reviews": "You have fewer reviews than the products buyers picked",
            "amazons_choice": "Winners carry Amazon's Choice",
            "prime": "Winners show the Prime badge",
            "ads": "Several winners were sponsored results",
        }.get(r.key, r.signal)
        body = f"{r.signal}: you {r.seller_value}; others {r.competitor_value}."
        if r.key in ("price", "market"):
            body += " Cherry does not change your price; decide whether the gap is worth closing."
        out.append(AdviceCard(key=r.key, title=title, body=body, fixable_by=r.fixable_by))
    return out


def banned_hits(text: str, competitor_brands: list[str], allowed_text: str = "") -> list[str]:
    """Competitor brands, superlatives/rankings, health claims, and safety wording. A safety word is allowed only
    when the exact phrase (word + next word, e.g. "safety lock") is already in the seller's own product data."""
    hits = [m.group(0) for m in SUPERLATIVES.finditer(text)] + [m.group(0) for m in HEALTH.finditer(text)]
    for m in SAFETY.finditer(text):
        phrase = (m.group(1) + (m.group(2) or "")).strip()
        if not (allowed_text and contains(allowed_text, phrase)):
            hits.append(m.group(1))
    for b in competitor_brands:
        if b and re.search(rf"\b{re.escape(b)}\b", text, re.I):
            hits.append(b)
    return hits


def remove_span(text: str, span: str) -> str:
    """Remove a claim span (case-insensitive) and tidy separators and dangling connector words."""
    out = re.sub(re.escape(span), "", text, flags=re.I) if span else text
    out = re.sub(r"\s*([,;:|–-])\s*([,;:|–-]\s*)+",
                 lambda m: f"{m.group(1)} " if m.group(1) in ",;:" else f" {m.group(1)} ", out)
    out = re.sub(r"\s{2,}", " ", out).strip(" ,;:|–-")
    out = re.sub(r"(?:[\s,;:|–-]+(?:with|for|and|of|in|to|on|by|the|a|an|&))+\s*$", "", out, flags=re.I).strip(" ,;:|–-")
    return out


STOP = {"the", "and", "for", "with", "of", "a", "an", "to", "in", "on", "by", "your", "you", "its", "it", "that",
        "this", "is", "are", "be", "from", "at", "as", "or"}


def _stem(t: str) -> str:
    return t[:-1] if len(t) > 3 and t.endswith("s") else t


def _covered(claim: str, text: str) -> bool:
    """>= claim_min_coverage of the claim's content words, and every number in it, occur in `text`."""
    q = {_stem(t) for t in _norm(text).split()}
    words = [_stem(t) for t in _norm(claim).split() if t not in STOP]
    if not words:
        return True
    if any(w not in q for w in words if any(ch.isdigit() for ch in w)):
        return False
    return sum(w in q for w in words) / len(words) >= get_settings().claim_min_coverage


def claim_supported(claim: str, quote: str | None, src: str) -> bool:
    """Supported via the verifier's quote: the quote really occurs in the source and covers the claim."""
    return bool(quote) and contains(src, quote) and _covered(claim, quote)


def seller_fields(snap: ProductSnapshot, usp: str | None) -> list[str]:
    """Each field of the seller's own data on its own: title, each bullet, each spec line, sentences of the
    description and the USP. A claim must be covered by ONE field (facts are not stitched across fields)."""
    sent = lambda t: [x for x in re.split(r"(?<=[.!?])\s+|\n+", t or "") if x.strip()]  # noqa: E731
    return [snap.title, *snap.bullets, *[f"{k}: {v}" for k, v in snap.product_information.items()],
            *sent(snap.description or ""), *sent(usp or "")]


def supported_anywhere(claim: str, quote: str | None, src: str, fields: list[str]) -> bool:
    return claim_supported(claim, quote, src) or any(_covered(claim, f) for f in fields)


def source_text(snap: ProductSnapshot, usp: str | None, source: str) -> str:
    src = (source or "").lower()
    if src.startswith("product_information"):
        key = source.split(":", 1)[1] if ":" in source else None
        if key:
            return next((v for k, v in snap.product_information.items() if k.lower() == key.lower().strip()), "")
        return " ".join(f"{k} {v}" for k, v in snap.product_information.items())
    return {"title": snap.title, "bullets": " ".join(snap.bullets), "description": snap.description or "",
            "usp": usp or ""}.get(src, "")


def all_sources(snap: ProductSnapshot, usp: str | None) -> str:
    return " ".join([snap.title, " ".join(snap.bullets), snap.description or "",
                     " ".join(f"{k} {v}" for k, v in snap.product_information.items()), usp or ""])


QSTOP = {"the", "and", "for", "with", "of", "a", "an", "to", "in", "on", "by", "my", "me", "i", "is", "are", "be",
         "want", "need", "looking", "show", "chahiye", "dikhao", "ke", "liye", "ka", "ki", "ek", "accha", "achha",
         "sa", "hai", "wala", "best", "good", "buy", "online", "under", "price", "rs", "below", "above", "please",
         "can", "you", "some", "that", "which", "kitchen", "home"}


FILLER = {"best", "for", "under", "i", "need", "want", "looking", "buy", "good", "cheap", "sasta", "top", "new",
          "online", "price", "rs", "rupees", "below", "above", "around", "within", "budget", "find", "show", "get",
          "me", "us", "batao", "dikhao", "do", "dijiye", "kya", "koi", "wala", "wali", "chahiye", "mujhe", "hamare",
          "hundred", "thousand", "lakh", "k", "use", "using", "people", "person", "family", "something", "one",
          "which", "what", "where", "how", "recommend", "suggest", "option", "options", "nice", "great", "quality"}
NUMBER_WORDS = {"two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8",
                "nine": "9", "ten": "10", "do": "2", "teen": "3", "char": "4", "paanch": "5"}
SPEC_COUNT_MAX = 20  # small numbers are spec counts (4 jars, 5 litre); larger ones are prices


def key_terms(query: str, brand_terms: list[str]) -> list[str]:
    """Key terms of a buyer search: content words without filler ("best", "for", "under", "I need"...), brand,
    prices, or words the listing may never use (the ban list). Number words become digits; small counts stay."""
    skip = QSTOP | FILLER | {t for b in brand_terms for t in _norm(b).split()}
    toks = _norm(query).split()
    out = []
    for i, t in enumerate(toks):
        nxt = toks[i + 1] if i + 1 < len(toks) else ""
        if t in NUMBER_WORDS and not (t in ("do", "teen") and not nxt):  # "four jars" -> "4"
            t = NUMBER_WORDS[t]
        if t.isdigit():
            if int(t) <= SPEC_COUNT_MAX and nxt and nxt not in ("hundred", "thousand", "k", "rs", "rupees"):
                out.append(t)
            continue
        if t in skip or len(t) <= 1 or SAFETY.fullmatch(t):
            continue
        out.append(t)
    return list(dict.fromkeys(out))


def matched_terms(terms: list[str], text: str) -> list[str]:
    have = {_stem(t) for t in _norm(text).split()}
    return [t for t in terms if _stem(t) in have]


def search_match(query: str, title: str, bullets: list[str], brand_terms: list[str]) -> tuple[float, list[str], list[str]]:
    """Share of the query's content words (no stop/filler words, no brand, no prices) present in title + bullets."""
    listing = {_stem(t) for t in _norm(" ".join([title, *bullets])).split()}
    skip = QSTOP | {t for b in brand_terms for t in _norm(b).split()}
    words = [t for t in dict.fromkeys(_norm(query).split()) if t not in skip and not t.isdigit() and len(t) > 1]
    if not words:
        return 1.0, [], []
    missing = [w for w in words if _stem(w) not in listing]
    return round(1 - len(missing) / len(words), 3), words, missing


def majority(votes: list[RerunDecision], seller: str) -> tuple[bool, bool, str | None, list[str]]:
    """(picked_seller, shortlisted_seller, majority pick, top3 of the first vote agreeing with it)."""
    ok = [v for v in votes if v.error is None and v.pick_asin]
    if not ok:
        return False, False, None, []
    need = len(ok) // 2 + 1
    picks = Counter(v.pick_asin for v in ok)
    pick, cnt = picks.most_common(1)[0]
    if cnt < need:
        pick = None
    picked = sum(v.pick_asin == seller for v in ok) >= need
    short = sum(seller in v.top3 for v in ok) >= need
    top3 = next((v.top3 for v in ok if v.pick_asin == pick), ok[0].top3)
    return picked, short, pick, top3


def agreed(votes: list[RerunDecision], seller: str) -> bool:
    """Every vote answered and they agree on the pick and on whether the seller is shortlisted."""
    return (bool(votes) and all(v.error is None and v.pick_asin for v in votes)
            and len({v.pick_asin for v in votes}) == 1 and len({seller in v.top3 for v in votes}) == 1)


def headline(fixed: list[RerunDecision], control: list[RerunDecision], held: set[str], votes: int) -> Headline:
    ok_f = [d for d in fixed if d.error is None]
    ok_c = [d for d in control if d.error is None]
    hf = sum(d.picked_seller for d in ok_f if d.persona_id in held)
    hc = sum(d.picked_seller for d in ok_c if d.persona_id in held)
    af = sum(d.picked_seller for d in ok_f)
    ac = sum(d.picked_seller for d in ok_c)
    sf = sum(d.shortlisted_seller for d in ok_f)
    sc = sum(d.shortlisted_seller for d in ok_c)
    diff = (af - ac) * 2 + (sf - sc)  # picks weigh more than shortlists
    return Headline(held_out_n=sum(d.persona_id in held for d in ok_f), held_out_fixed_picks=hf, held_out_control_picks=hc,
                    all_n=len(ok_f), all_fixed_picks=af, all_control_picks=ac, all_fixed_shortlists=sf,
                    all_control_shortlists=sc, votes_per_buyer=votes,
                    verdict="fix_better" if diff > 0 else "fix_worse" if diff < 0 else "no_difference")


def yes_no_question(claim: str) -> str:
    return f"Is this true for your product: “{claim.strip(' .')}”? (yes / no — if yes, add it to your listing or USP and we can use it)"


def split_rates(decisions: list[RerunDecision], ids: set[str]) -> SplitRates:
    ds = [d for d in decisions if d.persona_id in ids and d.error is None]
    n = len(ds)
    sh = sum(d.shortlisted_seller for d in ds)
    p = sum(d.picked_seller for d in ds)
    return SplitRates(n=n, shortlist=round(sh / n, 4) if n else 0.0, pick=round(p / n, 4) if n else 0.0,
                      shortlisted_n=sh, picked_n=p)


def live_split(results: dict[str, AgentResult], seller: str, ids: set[str]) -> SplitRates:
    rs = [r for pid, r in results.items() if pid in ids]
    n = len(rs)
    sh = sum(seller in r.top3 for r in rs)
    p = sum(r.pick_asin == seller for r in rs)
    return SplitRates(n=n, shortlist=round(sh / n, 4) if n else 0.0, pick=round(p / n, 4) if n else 0.0,
                      shortlisted_n=sh, picked_n=p)


def projected(before: ScoreRates, sr: SplitRates) -> ScoreRates:
    s = get_settings()
    score = 100 * (s.weight_discovery * before.discovery + s.weight_shortlist * sr.shortlist +
                   s.weight_pick * sr.pick + s.weight_real_ai * before.real_ai)
    return before.model_copy(update={"shortlist": sr.shortlist, "pick": sr.pick, "shortlisted_n": sr.shortlisted_n,
                                     "picked_n": sr.picked_n, "n_agents": sr.n, "cherry_score": round(score, 1),
                                     "projected": True})


def build_changes(orig_title: str, orig_bullets: list[str], fix: ListingFix) -> list[FixChange]:
    ch = [FixChange(id="title", label="Title", before=orig_title, after=fix.title)]
    for i, b in enumerate(fix.bullets):
        ch.append(FixChange(id=f"bullet:{i}", label=f"Bullet {i + 1}", before=orig_bullets[i] if i < len(orig_bullets) else None,
                            after=b))
    for a in fix.attributes:
        ch.append(FixChange(id=f"attr:{a.name}", label=f"Attribute: {a.name}", before=None, after=f"{a.name}: {a.value}"))
    if fix.search_terms:
        ch.append(FixChange(id="search_terms", label="Backend search terms", before=None, after=", ".join(fix.search_terms)))
    return ch


def mark_seller_provided(changes: list[FixChange], fix: ListingFix, facts: list[str],
                         answers: list[SellerAnswer]) -> list[FixChange]:
    """Flag changes that use a fact the seller gave: an attribute filled from a typed answer, or a change whose text
    contains a confirmed fact or a typed answer (answers shorter than 4 characters only count for attributes)."""
    from_answer = {f"attr:{a.name}" for a in fix.attributes if a.source == "seller_answer"}
    given = [*facts, *[a.value for a in answers if len(_norm(a.value)) >= 4]]
    return [c.model_copy(update={"provided_by_seller": c.id in from_answer or any(contains(c.after, g) for g in given)})
            for c in changes]


def accepted_text(orig_title: str, orig_bullets: list[str], changes: list[FixChange], accepted: list[str]) -> str:
    """Copy-ready listing: accepted changes; everything else stays as the seller has it now."""
    acc = set(accepted)
    by = {c.id: c for c in changes}
    title = by["title"].after if "title" in acc and "title" in by else orig_title
    n = max(len(orig_bullets), sum(1 for c in changes if c.id.startswith("bullet:")))
    bullets = []
    for i in range(n):
        cid = f"bullet:{i}"
        if cid in acc and cid in by:
            bullets.append(by[cid].after)
        elif i < len(orig_bullets):
            bullets.append(orig_bullets[i])
    lines = ["TITLE", title, "", "BULLETS", *[f"- {b}" for b in bullets]]
    attrs = [by[c].after for c in by if c.startswith("attr:") and c in acc]
    if attrs:
        lines += ["", "ATTRIBUTES", *attrs]
    if "search_terms" in acc and "search_terms" in by:
        lines += ["", "SEARCH TERMS", by["search_terms"].after]
    return "\n".join(lines)


BUSY_MESSAGE = "Our free AI models are busy right now. Try again in a few minutes."
GENERIC_FAILURE = "The fix could not be finished. Try again in a few minutes."


def _short_status(why: str) -> str:
    w = why.lower()
    if "daily limit" in w or "exhausted" in w or "per-day" in w:
        return "out of free requests for today"
    if "429" in w or "rate limit" in w:
        return "busy (rate limited)"
    if m := re.search(r"http (5\d\d)", w):
        return f"unavailable (HTTP {m.group(1)})"
    if "timeout" in w:
        return "timed out"
    if "network" in w:
        return "connection error"
    if "invalid output" in w:
        return "invalid answer"
    if m := re.search(r"http (4\d\d)", w):
        return f"rejected (HTTP {m.group(1)})"
    if "not configured" in w or "no limits" in w or "refused" in w:
        return "not available"
    return "failed"


def public_error(raw: str | None) -> tuple[str, list[ErrorDetail]]:
    """User-facing message + (model, short status) pairs from a raw failure. Nothing raw reaches the UI."""
    if raw in (BUSY_MESSAGE, GENERIC_FAILURE):
        return raw, []
    m = re.search(r"all LLM targets failed for [\w-]+: (.*)$", raw or "", re.S)
    if not m:
        return GENERIC_FAILURE, []
    by_model: dict[str, str] = {}
    for part in m.group(1).split(" | "):
        model, sep, why = part.partition(": ")
        if sep and model.strip():
            by_model[model.strip()] = _short_status(why)  # the last attempt per model wins
    return BUSY_MESSAGE, [ErrorDetail(model=k, status=v) for k, v in by_model.items()]


def _change_id(llm_change: str) -> str | None:
    """LLM uses 1-based bullets ("bullet:1"); FixChange ids are 0-based ("bullet:0")."""
    c = llm_change.strip().lower().replace(" ", "")
    if c in ("title", "search_terms"):
        return c
    m = re.fullmatch(r"bullet:?(\d+)", c)
    return f"bullet:{int(m.group(1)) - 1}" if m and int(m.group(1)) >= 1 else None


def field_of(change_id: str) -> str | None:
    """FixChange id -> the listing field whose rule it cites."""
    if change_id in ("title", "search_terms", "description"):
        return change_id
    if change_id.startswith("bullet:"):
        return "bullets"
    if change_id.startswith("attr:"):
        return "attributes"
    return None


def attach_citations(changes: list[FixChange], citations: list[RuleCitationLLM], gl: Retrieval,
                     rule_fixes: list[RuleFix]) -> tuple[list[FixChange], list[str]]:
    """Cite per field, chosen by code: a change cites the chunk retrieved for its field (e.g. the "Titles" section for
    the title) plus any rule code enforced on it; with no chunk naming the field it says "no specific rule found".
    The LLM's own citations are no longer attached; IDs it cited that were not retrieved are returned for the record."""
    dropped = [rid for c in citations for rid in c.rule_ids if rid not in gl.ids]
    enforced: dict[str, list[str]] = {}
    for rf in rule_fixes:
        cid = _change_id(rf.field)
        if cid and rf.rule_id in gl.ids:
            enforced.setdefault(cid, []).append(rf.rule_id)
    out = []
    for ch in changes:
        fr = gl.fields.get(field_of(ch.id) or "")
        ids = list(dict.fromkeys(([fr.rule_id] if fr and fr.rule_id else []) + enforced.get(ch.id, [])))
        note = None if ids else ("no specific rule found" if gl.status == "loaded" else "guidelines not loaded")
        out.append(ch.model_copy(update={"rule_ids": ids, "rule_note": note,
                                         "rule_quote": fr.quote if fr and fr.rule_id else None}))
    if dropped:
        log.info("dropped %d citation(s) of rule IDs that were not retrieved: %s", len(dropped), sorted(set(dropped)))
    return out, list(dict.fromkeys(dropped))


class FixRun:
    def __init__(self, audit_id: str, user_id: str, router: LLMRouter | None = None) -> None:
        self.audit_id, self.user_id = audit_id, user_id
        self.router = router or get_router()
        self.ch = events.channel(f"fix:{audit_id}")

    def step(self, name: str, message: str, data: dict | None = None) -> None:
        self.ch.publish(name, {"message": message, **(data or {})})

    async def run(self) -> None:
        db = await get_service_client()
        try:
            await self._run(db)
        except Exception as e:
            log.exception("fix %s failed", self.audit_id)  # the full error goes to the server log only
            msg, details = public_error(f"{type(e).__name__}: {e}")
            await self._save(db, {"status": "failed", "error": msg, "error_details": [d.model_dump() for d in details]})
            self.ch.publish("fix_failed", {"error": msg})
        finally:
            events.drop_later(f"fix:{self.audit_id}")

    async def _save(self, db, patch: dict) -> None:
        row = (await db.table("fixes").select("id,data").eq("audit_id", self.audit_id).order("created_at", desc=True)
               .limit(1).execute()).data
        if row:
            data = {**row[0]["data"], **patch}
            upd = {"data": data}
            if patch.get("after"):
                upd["projected_score"] = patch["after"]
            await db.table("fixes").update(upd).eq("id", row[0]["id"]).execute()

    async def _run(self, db) -> None:
        a = (await db.table("audits").select("*, tracked_products(usp)").eq("id", self.audit_id).execute()).data[0]
        seller = ProductSnapshot.model_validate(a["snapshot"])
        usp = (a.get("tracked_products") or {}).get("usp")
        prev = (await db.table("fixes").select("data").eq("audit_id", self.audit_id).order("created_at", desc=True)
                .limit(1).execute()).data
        pdata = prev[0]["data"] if prev else {}
        seller_facts = list(pdata.get("seller_facts") or [])
        # typed answers and skips carry over to the next fix of this audit (answers are seller-provided facts)
        seller_answers = [SellerAnswer.model_validate(x) for x in pdata.get("seller_answers") or []]
        skipped_ids = {q["id"] for q in pdata.get("open_questions") or [] if q.get("skipped")}
        if seller_facts or seller_answers:  # "yes" answers and typed answers: same standing as the USP
            usp = "\n".join([x for x in [usp] if x] + [f"Seller confirmed: {f}." for f in seller_facts]
                            + [f"Seller provided: {answer_text(a)}." for a in seller_answers])
        v = (await db.table("verdicts").select("data,score").eq("audit_id", self.audit_id).execute()).data[0]
        rows = [EvidenceRow.model_validate(r) for r in v["data"]["verdict"]["evidence_table"]]
        reasons = [Reason.model_validate(r) for r in v["data"]["verdict"]["reasons"]]
        per_query = [QueryOutcome.model_validate(q) for q in v["data"].get("per_query") or []]
        before = ScoreRates.model_validate(v["score"])
        personas = [Persona.model_validate(p["data"]) for p in
                    (await db.table("personas").select("data").eq("audit_id", self.audit_id).execute()).data]
        runs = (await db.table("agent_runs").select("persona_id,status,steps,result").eq("audit_id", self.audit_id)
                .eq("phase", "before").execute()).data
        results = {r["persona_id"]: AgentResult.model_validate(r["result"]) for r in runs if r["status"] == "done" and r["result"]}
        inspected = {r["persona_id"]: next((st["data"].get("inspected") or [] for st in r["steps"] if st["step_type"] == "inspect"), [])
                     for r in runs if r["persona_id"] in results}
        comp_asins = sorted({x for lst in inspected.values() for x in lst if x != seller.asin})
        prows = (await db.table("products").select("asin,snapshot").eq("domain", "in").in_("asin", comp_asins).execute()).data if comp_asins else []
        products = {r["asin"]: ProductSnapshot.model_validate(r["snapshot"]) for r in prows}
        winners = sorted({r.pick_asin for r in results.values() if r.pick_asin and r.pick_asin != seller.asin and r.pick_asin in products})
        competitor_brands = sorted({b for a_ in comp_asins if a_ in products
                                    for b in [products[a_].brand] if b and b.lower() != (seller.brand or "").lower()})

        await db.table("fixes").insert({"audit_id": self.audit_id, "user_id": self.user_id, "data": FixResult(
            audit_id=self.audit_id, status="running", original_title=seller.title,
            original_bullets=seller.bullets, before=before).model_dump(mode="json")}).execute()

        # ---------------------------------------------------------------- 1) fixer
        self.step("fix_step", "Writing the new listing")
        missing = []
        spec_row = next((r for r in rows if r.key == "spec_coverage"), None)
        if spec_row and spec_row.seller_behind:
            missing = [m for m in (x.split(":")[0].strip() for x in spec_row.competitor_value.split(";") if x.strip())
                       if is_spec_key(m)]  # audits saved before the spec-key filter may still list contact rows
        from app.pipeline.personas import brand_terms_for
        bt = brand_terms_for(seller)
        missed = [q for q in per_query if q.outcome == "not_found"]
        lost_train = [q.query for q in per_query if q.outcome != "won" and
                      next((p.split for p in personas if p.persona_id == q.persona_id), "") == "train"]
        listing_reasons = [r.reason for r in reasons if r.fixable_by == "listing"]
        # Amazon guideline chunks (Postgres full-text search; never scrapes during a fix)
        self.step("fix_step", "Looking up Amazon's listing rules")
        gl = await retrieve(seller.product_category, ["title", "bullets", "description"], [r.reason for r in reasons])
        rules_block = [{"id": r.id, "region": r.region, "heading": r.heading, "text": r.body[:1500]} for r in gl.rules]
        user = "\n".join([
            data_block("current_listing", json.dumps({"title": seller.title, "bullets": seller.bullets,
                                                      "product_information": seller.product_information,
                                                      "description": seller.description}, ensure_ascii=False)),
            data_block("seller_usp", usp or "(none given)"),
            data_block("listing_problems", json.dumps(listing_reasons, ensure_ascii=False)),
            data_block("missing_spec_names", json.dumps(missing, ensure_ascii=False)),
            data_block("buyer_queries_lost", json.dumps(lost_train, ensure_ascii=False)),
            data_block("missed_search_key_terms", json.dumps([{"query": q.query, "key_terms": key_terms(q.query, bt)}
                                                              for q in missed], ensure_ascii=False)),
            data_block("winners_reference_only", json.dumps([{"title": products[w].title, "bullets": products[w].bullets[:5]}
                                                             for w in winners[:4]], ensure_ascii=False)),
            data_block("amazon_rules", json.dumps(rules_block, ensure_ascii=False)),
        ])
        out, _ = await self.router.run_structured("fixer", FIXER_SYSTEM, user, FixerOutput, max_output_tokens=4000,
                                                  temperature=0.4, audit_id=self.audit_id, user_id=self.user_id)
        removed: list[RemovedClaim] = []
        cited_by = out.rule_citations
        questions = list(out.questions_for_seller)
        title = out.title.strip()[:200]
        bullets = [b.strip() for b in out.bullets if b.strip()][:5]

        # attributes: value must literally occur in the claimed source
        attrs: list[FixAttribute] = []
        def asked(name: str) -> bool:
            return any(contains(q, name) for q in questions)
        for at in out.attributes:
            if at.name.lower() not in {m.lower() for m in missing}:
                continue  # attributes are only for specs the winners state and the seller is missing
            if contains(source_text(seller, usp, at.source), at.value):
                attrs.append(FixAttribute(name=at.name, value=at.value, source=at.source))
            elif not asked(at.name):
                questions.append(f"What is your product's {at.name}? (not found in your listing or USP)")
        answered = {a.id: a for a in seller_answers}
        for mname in missing:  # a spec the seller typed an answer for: use exactly what they typed
            a = answered.get(question_id_for_spec(mname))
            if a and not any(x.name.lower() == mname.lower() for x in attrs):
                attrs.append(FixAttribute(name=mname, value=a.value, source="seller_answer"))
        for mname in missing:
            if not any(x.name.lower() == mname.lower() for x in attrs) and not asked(mname):
                questions.append(f"What is your product's {mname}? Winning products state it; your listing does not.")

        # ---------------------------------------------------------------- 2) claim verifier
        self.step("fix_step", "Verifying every claim against your product data")
        sources_block = data_block("sources", json.dumps({"title": seller.title, "bullets": seller.bullets,
                                                         "product_information": seller.product_information,
                                                         "description": seller.description, "usp": usp or ""}, ensure_ascii=False))
        everything = all_sources(seller, usp)
        fields = seller_fields(seller, usp)

        async def verify(t: str, bl: list[str]) -> list[Claim]:
            vuser = "\n".join([data_block("rewrite", json.dumps({"title": t, "bullets": bl}, ensure_ascii=False)), sources_block])
            try:
                vout, _ = await self.router.run_structured("claim_verifier", VERIFIER_SYSTEM, vuser, VerifierOutput,
                                                           max_output_tokens=4000, temperature=0.0,
                                                           audit_id=self.audit_id, user_id=self.user_id)
            except LLMAllFailed:
                log.warning("fix %s: claim verifier unavailable, fix not published", self.audit_id)
                raise  # run() shows the "free models are busy" message; the full error is logged there
            out_claims = []
            for c in vout.claims:
                src_txt = source_text(seller, usp, c.source) if c.source != "none" else ""
                ok = supported_anywhere(c.text, c.quote, src_txt or everything, fields)
                out_claims.append(Claim(location=c.location, text=c.text, source=c.source, quote=c.quote or None, supported=ok))
            return out_claims

        claims = await verify(title, bullets)
        bad = [c.text for c in claims if not c.supported and c.text.strip()]
        if bad:  # one re-ask: rewrite without the unsupported claims, then verify again
            self.step("fix_step", f"Rewriting without {len(bad)} unsupported claim(s)")
            redo, _ = await self.router.run_structured(
                "fixer", FIXER_SYSTEM, user + "\n\nYour previous rewrite:\n" + json.dumps({"title": title, "bullets": bullets}, ensure_ascii=False)
                + "\nThese claims have NO source in the product data or USP and must not appear: " + json.dumps(bad, ensure_ascii=False)
                + "\nRewrite the title and the 5 bullets without them; keep everything that is supported.",
                FixerOutput, max_output_tokens=4000, temperature=0.3, audit_id=self.audit_id, user_id=self.user_id)
            title = redo.title.strip()[:200] or title
            bullets = [x.strip() for x in redo.bullets if x.strip()][:5] or bullets
            cited_by = redo.rule_citations or cited_by
            for c in claims:
                if not c.supported and c.text.strip():
                    removed.append(RemovedClaim(location=c.location, text=c.text, why="no source in your product data or USP; rewritten without it"))
            claims = await verify(title, bullets)

        why = "no source in your product data or USP"
        for c in claims:  # still unsupported after the re-ask: cut from the title, drop whole bullets
            if c.supported or not c.text.strip():
                continue
            if contains(title, c.text):
                cut = remove_span(title, c.text)
                if not contains(cut, c.text) and len(cut) >= 20:
                    title = cut
                    removed.append(RemovedClaim(location="title", text=c.text, why=why))
                else:
                    title = seller.title
                    removed.append(RemovedClaim(location="title", text=c.text, why=why + "; title kept as it is now"))
                continue
            for i, bl in enumerate(bullets):
                if bl and contains(bl, c.text):
                    removed.append(RemovedClaim(location=f"bullet:{i + 1}", text=c.text, why=why + "; bullet removed"))
                    bullets[i] = ""
                    break
        bullets = [x for x in bullets if x]

        # ---------------------------------------------------------------- 3) banned words (code)
        allowed = all_sources(seller, usp)
        banned_why = "banned: competitor brand, ranking, or health/safety claim"
        for hit in banned_hits(title, competitor_brands, allowed):
            removed.append(RemovedClaim(location="title", text=hit, why=banned_why))
            title = remove_span(title, hit)
        title = title or seller.title
        for i, bl in enumerate(bullets):
            hits = banned_hits(bl, competitor_brands, allowed) if bl else []
            if hits:
                removed.append(RemovedClaim(location=f"bullet:{i + 1}", text=bl, why=f"{banned_why} ({', '.join(hits)}); bullet removed"))
                bullets[i] = ""
        bullets = [b for b in bullets if len(b) >= 25]
        terms = []
        for t in out.search_terms:
            if banned_hits(t, competitor_brands, allowed) or (seller.brand and contains(t, seller.brand)):
                continue
            terms.append(t.strip().lower())
        terms = list(dict.fromkeys(x for x in terms if x))[:10]

        # ---------------------------------------------------------------- 3b) Amazon rules (parsed from the guideline text)
        title, bullets, rule_fixes = enforce(title, bullets, gl.parsed, allowed)
        bullets = [b for b in bullets if len(b) >= 25]
        left = violations(title, bullets, gl.parsed, allowed)
        if left:  # enforce() should leave nothing; never publish a rewrite that breaks a retrieved rule
            log.warning("fix %s: %d rule violation(s) left after enforcement; keeping the current title/bullets",
                        self.audit_id, len(left))
            title, bullets = seller.title, list(seller.bullets)

        yes_no = []
        for rc in removed:  # every claim we removed for lack of a source becomes a yes/no question for the seller
            if rc.why.startswith("no source") and rc.text.strip():
                qid = "q" + str(abs(hash(_norm(rc.text))) % 10**8)
                if not any(y["id"] == qid for y in yes_no):
                    yes_no.append({"id": qid, "claim": rc.text.strip(" ."), "question": yes_no_question(rc.text)})
        fix = ListingFix(title=title, bullets=bullets, attributes=attrs, search_terms=terms, advice=advice_cards(rows),
                         removed_claims=removed, questions_for_seller=list(dict.fromkeys(questions)), claims=claims)
        changes = mark_seller_provided(build_changes(seller.title, seller.bullets, fix), fix, seller_facts, seller_answers)
        open_qs = [q.model_copy(update={"skipped": q.id in skipped_ids})
                   for q in merge_questions(fix.questions_for_seller) if q.id not in answered]
        changes, dropped = attach_citations(changes, cited_by, gl, rule_fixes)
        guidelines = GuidelinesUsed(status=gl.status, note=gl.note, query=gl.query, rules=gl.rules, parsed_rules=gl.parsed,
                                    rule_fixes=rule_fixes, dropped_citations=dropped,
                                    field_rules=list(gl.fields.values()))
        await self._save(db, {"fix": fix.model_dump(mode="json"), "changes": [c.model_dump() for c in changes],
                              "yes_no": yes_no, "seller_facts": seller_facts,
                              "open_questions": [q.model_dump() for q in open_qs],
                              "seller_answers": [a.model_dump() for a in seller_answers],
                              "guidelines": guidelines.model_dump(mode="json")})
        self.ch.publish("fix_ready", {"message": f"Rewrite ready: {len(changes)} proposed changes, "
                                                 f"{len(removed)} claims removed, {len(fix.questions_for_seller)} questions",
                                      "changes": len(changes)})

        # ---------------------------------------------------------------- 4) re-run (fixed vs control)
        self.step("rerun_step", f"Re-running {len(results)} buyers × {get_settings().rerun_votes} votes on your fixed listing "
                                f"and, as control, your current listing")
        spec_view = {k: v for k, v in seller.product_information.items() if is_spec_key(k)}
        fixed_snap = seller.model_copy(update={"title": fix.title, "bullets": fix.bullets or seller.bullets})
        fixed_rec = compact_from_snapshot(fixed_snap).model_copy(
            update={"specs": {**spec_view, **{a.name: a.value for a in fix.attributes}}})
        control_rec = compact_from_snapshot(seller).model_copy(update={"specs": spec_view})
        pindex = {p.persona_id: (i + 1, p) for i, p in enumerate(sorted(personas, key=lambda p: p.persona_id))}

        async def decide_once(pid: str, mode: str) -> RerunDecision:
            idx, p = pindex[pid]
            own = [compact_from_snapshot(products[x]).model_copy(
                update={"specs": {k: v for k, v in products[x].product_information.items()
                                  if is_spec_key(k)}})
                   for x in inspected.get(pid, []) if x in products and x != seller.asin][:3]
            cands = [*own, fixed_rec if mode == "fixed" else control_rec]
            cands.sort(key=lambda r: r.asin)  # same deterministic order in both modes
            u = "\n".join([data_block("persona", json.dumps({k: getattr(p, k) for k in (
                "name", "age_band", "city_tier", "budget_inr", "priorities", "deal_breakers", "expertise")}, ensure_ascii=False)),
                data_block("candidates", json.dumps([c.model_dump(exclude_none=True) for c in cands], ensure_ascii=False))])
            try:
                d, meta = await self.router.run_structured(route_for_buyer_agent(idx), RERUN_SYSTEM, u, DecideOutput,
                                                           max_output_tokens=3000, temperature=get_settings().agent_temperature,
                                                           audit_id=self.audit_id, user_id=self.user_id, cooldown=cool)
            except LLMAllFailed as e:
                return RerunDecision(persona_id=pid, split=p.split, mode=mode, error=str(e)[:300])
            valid = {c.asin for c in cands}
            top3 = [x for x in dict.fromkeys([d.pick_asin, *d.top3]) if x in valid][:3]
            dec = RerunDecision(persona_id=pid, split=p.split, mode=mode, pick_asin=d.pick_asin if d.pick_asin in valid else None,
                                top3=top3, picked_seller=d.pick_asin == seller.asin, shortlisted_seller=seller.asin in top3,
                                reason=d.deciding_factor)
            return dec

        votes_n = get_settings().rerun_votes

        async def decide(pid: str, mode: str) -> RerunDecision:
            _idx, p = pindex[pid]
            # ask a bare majority first; if those votes agree on the pick AND on the shortlist, the remaining votes
            # cannot change either result, so they are not asked (shown as "2 of 2 agreed")
            need = votes_n // 2 + 1
            vs = list(await asyncio.gather(*(decide_once(pid, mode) for _ in range(need))))
            early = votes_n > need and agreed(vs, seller.asin)
            if not early:
                vs += await asyncio.gather(*(decide_once(pid, mode) for _ in range(votes_n - need)))
            ok = [v for v in vs if v.error is None]
            if not ok:
                return RerunDecision(persona_id=pid, split=p.split, mode=mode, error=vs[0].error)
            picked, short, pick, top3 = majority(ok, seller.asin)
            dec = RerunDecision(persona_id=pid, split=p.split, mode=mode, pick_asin=pick, top3=top3, picked_seller=picked,
                                shortlisted_seller=short, reason=next((v.reason for v in ok if v.pick_asin == pick), ok[0].reason),
                                votes=[v.pick_asin for v in vs], shortlist_votes=sum(seller.asin in v.top3 for v in ok),
                                stopped_early=early)
            if mode == "fixed":
                yes = sum(v == seller.asin for v in dec.votes)
                msg = (f"{p.name}: {len(vs)} of {len(vs)} agreed ({'picked your fixed listing' if dec.picked_seller else 'picked a competitor'}; "
                       f"vote {votes_n} not needed)" if early else
                       f"{p.name}: {yes} of {len(dec.votes)} votes picked your fixed listing")
                self.ch.publish("rerun_step", {"message": msg,
                                               "persona_id": pid, "picked_seller": dec.picked_seller})
            return dec

        pids = sorted(results)
        cool = Cooldown(get_settings().rerun_cooldown_s)  # per fix run; shared by every re-run call below
        decisions = await asyncio.gather(*(decide(pid, m) for pid in pids for m in ("fixed", "control")))
        fixed = [d for d in decisions if d.mode == "fixed"]
        control = [d for d in decisions if d.mode == "control"]
        all_ids = set(pids)
        held = {p.persona_id for p in personas if p.split == "held_out"} & all_ids
        after = projected(before, split_rates(fixed, all_ids))
        ctrl = projected(before, split_rates(control, all_ids))
        # agent_runs phase=after (fixed listing decisions)
        for d in fixed:
            await db.table("agent_runs").upsert({
                "audit_id": self.audit_id, "user_id": self.user_id, "persona_id": d.persona_id, "phase": "after",
                "status": "failed" if d.error else "done", "error": d.error,
                "result": None if d.error else AgentResult(
                    persona_id=d.persona_id, discovered=results[d.persona_id].discovered,
                    organic_position=results[d.persona_id].organic_position, top3=d.top3, pick_asin=d.pick_asin,
                    per_candidate_reasons={}, deciding_factor=d.reason or "", phase="after").model_dump(mode="json"),
                "finished_at": datetime.now(UTC).isoformat()}, on_conflict="audit_id,persona_id,phase").execute()
        split_of = {p.persona_id: p.split for p in personas}
        after_text = " ".join([fix.title, *fix.search_terms])
        sm = []
        for q in missed:  # word match on the searches that did NOT find the product
            terms = key_terms(q.query, bt)
            mb, ma = matched_terms(terms, seller.title), matched_terms(terms, after_text)
            sm.append(SearchMatch(persona_id=q.persona_id, split=split_of.get(q.persona_id, "train"), query=q.query,
                                  key_terms=terms, matched_before=mb, matched_after=ma,
                                  matches_before=bool(terms) and len(mb) == len(terms),
                                  matches_after=bool(terms) and len(ma) == len(terms)))
        patch = {
            "headline": headline(fixed, control, held, get_settings().rerun_votes).model_dump(),
            "search_match": [m.model_dump() for m in sm], "missed_searches": len(sm),
            "missed_matched_before": sum(m.matches_before for m in sm),
            "missed_matched_after": sum(m.matches_after for m in sm),
            "status": "done", "after": after.model_dump(mode="json"), "control": ctrl.model_dump(mode="json"),
            "held_out_before": live_split(results, seller.asin, held).model_dump(),
            "held_out_after": split_rates(fixed, held).model_dump(),
            "held_out_control": split_rates(control, held).model_dump(),
            "decisions": [d.model_dump() for d in decisions],
        }
        await self._save(db, patch)
        hl = Headline.model_validate(patch["headline"])
        self.ch.publish("rerun_done", {"message": f"Fixed vs current listing, same test: {hl.all_fixed_picks} vs {hl.all_control_picks} "
                                                  f"of {hl.all_n} buyers pick you (held-out {hl.held_out_fixed_picks} vs "
                                                  f"{hl.held_out_control_picks} of {hl.held_out_n})", "after": after.cherry_score,
                                       "control": ctrl.cherry_score, "before": before.cherry_score})
