"""Mention detection for real AI answers — code first, LLM only for the ambiguous band."""
import re
from dataclasses import dataclass

from app.core.config import get_settings
from app.schemas.product import ProductSnapshot

STOP = {"the", "and", "for", "with", "from", "this", "that", "your", "you", "all", "new", "best", "buy", "online",
        "india", "pack", "set", "size", "color", "colour", "black", "white", "silver", "blue", "red", "grey",
        "of", "in", "to", "a", "an", "by", "up", "max", "free", "years", "year", "warranty"}


@dataclass
class MentionResult:
    method: str  # exact | fuzzy | ambiguous | none
    matched_text: str | None
    score: float | None


def _tokens(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", s.lower())


def _snippet(text: str, start: int, end: int, pad: int = 70) -> str:
    return text[max(0, start - pad): min(len(text), end + pad)].replace("\n", " ").strip()


def distinctive_tokens(snap: ProductSnapshot, brand_terms: list[str], category_words: list[str],
                       reference_titles: list[str] | None = None) -> list[str]:
    """Seller-name tokens that identify THIS product: not brand/category/stop words, and rare among the
    titles of the live Amazon category search (generic attributes like 'induction' are excluded)."""
    name = snap.main_title or " ".join(snap.title.split()[:10])
    skip = set(STOP) | set(category_words) | {t for b in brand_terms for t in _tokens(b)}
    cand = [t for t in dict.fromkeys(_tokens(name)) if len(t) > 2 and t not in skip]
    titles = [set(_tokens(t)) for t in (reference_titles or []) if t]
    if titles:
        limit = get_settings().mention_generic_share
        cand = [t for t in cand if sum(t in ts for ts in titles) / len(titles) < limit]
    return cand


def detect(answer: str, links: list[str], snap: ProductSnapshot, *, brand_terms: list[str],
           category_words: list[str], reference_titles: list[str] | None = None) -> MentionResult:
    """Product-level mention:
      exact        ASIN (or an Amazon link with it) in the answer or its links
      brand_model  brand + distinctive model words (share >= mention_fuzzy_high) in one sentence
      ambiguous    brand + some model words (0 < share < high) -> caller asks the LLM
      brand_only   brand present but no model words -> shown separately, not a product mention
      none         neither
    """
    text = answer or ""
    blob = text + "\n" + "\n".join(links)
    m = re.search(re.escape(snap.asin), blob, re.I)
    if m:
        return MentionResult("exact", _snippet(blob, m.start(), m.end()), 1.0)
    brands = [b for b in brand_terms if len(b) >= 3]
    if not brands:
        return MentionResult("none", None, 0.0)
    toks = distinctive_tokens(snap, brand_terms, category_words, reference_titles)
    s = get_settings()
    best, best_seg, brand_seen = 0.0, None, None
    for seg in re.split(r"(?<=[.!?])\s+|\n+", blob):
        if not any(re.search(rf"\b{re.escape(b)}\b", seg, re.I) for b in brands):
            continue
        brand_seen = brand_seen or seg.strip()
        if not toks:
            continue
        present = set(_tokens(seg))
        score = sum(1 for t in toks if t in present) / len(toks)
        if score > best:
            best, best_seg = score, seg.strip()
    if brand_seen is None:
        return MentionResult("none", None, 0.0)
    if best >= s.mention_fuzzy_high:
        return MentionResult("brand_model", (best_seg or "")[:300], round(best, 2))
    if best > 0:
        return MentionResult("ambiguous", (best_seg or "")[:300], round(best, 2))
    return MentionResult("brand_only", brand_seen[:300], 0.0)
