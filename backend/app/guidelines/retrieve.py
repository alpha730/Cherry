"""Guideline retrieval: Postgres full-text search (tsvector + ts_rank) over public.guideline_chunks.

Zero LLM tokens and no embeddings. The query is an OR of plain words from the product category, the listing fields
being fixed and the "why you lost" reasons. Never scrapes: an audit only reads what the weekly ingest stored.
"""
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.core.config import get_settings
from app.schemas.analysis import FieldRule, GuidelineRule, ParsedRule

from .rules import parse_rules

log = logging.getLogger(__name__)

FIELD_TERMS = {"title": "title", "bullets": "bullet points about this item", "description": "product description"}
STOP = set("""a an and are as at be been but by can could did do does for from had has have how i if in into is it its
its just more most no not of on or our out over so than that the their them then there these they this to too up use
used using very was we were what when where which while who why will with without you your yours product products
item items amazon seller sellers buyer buyers listing listings winners winner median across average vs versus
compared present percent""".split())


def build_query(category: str | None, fields: list[str], reasons: list[str], max_terms: int = 40) -> str:
    """OR-query for to_tsquery: 'title | bullet | kettle | ...' (alphanumeric words only, so it can't inject)."""
    parts = [category or ""] + [FIELD_TERMS.get(f, f) for f in fields] + list(reasons)
    words: list[str] = []
    for w in re.findall(r"[a-z][a-z0-9]{2,}", " ".join(parts).lower()):
        if w not in STOP and w not in words:
            words.append(w)
    return " | ".join(words[:max_terms])


# Per-field retrieval. A field cites a chunk only if the chunk's text names that field; "search terms" needs the words
# "search terms" or backend/generic keywords (a chunk about ads or keyword-rich titles is not a search-terms rule).
FIELD_QUERY = {"title": "title | titles", "bullets": "bullet | bullets | points", "description": "description | descriptions",
               "search_terms": "search | terms | backend | keywords", "attributes": "attribute | attributes"}
FIELD_RE = {"title": re.compile(r"\btitles?\b", re.I),
            "bullets": re.compile(r"\bbullet(?:s|\s+points?)?\b", re.I),
            "description": re.compile(r"\bdescriptions?\b", re.I),
            "search_terms": re.compile(r"\bsearch\s+terms?\b|\b(?:backend|generic)\s+keywords?\b", re.I),
            "attributes": re.compile(r"\battributes?\b", re.I)}
FIELDS = tuple(FIELD_QUERY)


def field_quote(body: str, rx: re.Pattern) -> tuple[int, str] | None:
    """Where a chunk talks about a field, strongest first: 3 = a section headed by it ("### Titles" + its lines),
    2 = a labelled item ("Title" then "200 characters max, ..."), 1 = a sentence that names it. None: not mentioned."""
    lines = [ln.strip() for ln in body.splitlines()]
    for i, ln in enumerate(lines):
        if ln.startswith("#") and rx.search(ln):
            sec = [ln.lstrip("# ").strip()]
            for nxt in lines[i + 1:]:
                if nxt.startswith("#") or nxt.startswith("**"):
                    break
                if nxt:
                    sec.append(nxt)
            return 3, "\n".join(sec)[:700]
    for i, ln in enumerate(lines):
        if rx.fullmatch(ln):
            nxt = next((x for x in lines[i + 1:] if x), "")
            if nxt and not re.fullmatch(r"\d+\.?", nxt):
                return 2, f"{ln}: {nxt}"[:700]
    for ln in lines:
        if rx.search(ln) and not ln.startswith("#"):
            return 1, ln[:700]
    return None


class GuidelineStore(Protocol):
    async def search(self, q: str, k: int) -> list[dict]: ...
    async def all_chunks(self) -> list[dict]: ...


class SupabaseGuidelineStore:
    async def search(self, q: str, k: int) -> list[dict]:
        from app.core.supabase import get_service_client
        db = await get_service_client()
        return (await db.rpc("search_guidelines", {"q": q, "k": k}).execute()).data or []

    async def all_chunks(self) -> list[dict]:
        from app.core.supabase import get_service_client
        db = await get_service_client()
        return (await db.table("guideline_chunks").select("id,region,source_key,source_url,source_title,heading,body,fetched_at").execute()).data or []


@dataclass
class Retrieval:
    status: str  # "loaded" | "not_loaded"
    query: str
    rules: list[GuidelineRule] = field(default_factory=list)
    parsed: list[ParsedRule] = field(default_factory=list)
    note: str | None = None
    fields: dict[str, FieldRule] = field(default_factory=dict)  # field -> the chunk it cites (rule_id None: no rule)

    @property
    def ids(self) -> set[str]:
        return {r.id for r in self.rules}


NOT_LOADED = "Amazon guidelines not loaded: this rewrite follows Cherry's own listing rules only."


def _rule(row: dict[str, Any]) -> GuidelineRule:
    return GuidelineRule(id=row["id"], region=row["region"], heading=row["heading"], body=row["body"],
                         source_url=row["source_url"], source_title=row.get("source_title"),
                         fetched_at=str(row["fetched_at"]))


async def retrieve(category: str | None, fields: list[str], reasons: list[str], *, k: int | None = None,
                   store: GuidelineStore | None = None) -> Retrieval:
    q = build_query(category, fields, reasons)
    store = store or SupabaseGuidelineStore()
    try:
        all_rows = await store.all_chunks()
        if not all_rows:
            return Retrieval("not_loaded", q, note=NOT_LOADED)
        rows = await store.search(q, k or get_settings().guideline_top_k) if q else []
    except Exception as e:  # table/function missing (migration not run) or DB down: the fix still runs without rules
        log.warning("guideline retrieval unavailable (%s); fixing without Amazon rules", type(e).__name__)
        return Retrieval("not_loaded", q, note=NOT_LOADED)
    parsed = parse_rules(all_rows)  # hard rules come from all guideline text, not only the top-k
    rules = [_rule(r) for r in rows]
    # chunks that hold a parsed hard rule (title length, no ALL CAPS, ...) apply to every fix: always include them
    by_id = {r["id"]: r for r in all_rows}
    for p in parsed:
        if p.chunk_id in by_id and p.chunk_id not in {r.id for r in rules}:
            rules.append(_rule(by_id[p.chunk_id]))
    fields: dict[str, FieldRule] = {}
    for f in FIELDS:  # a separate search per field; the best chunk is the one that talks about the field most directly
        try:
            hits = await store.search(FIELD_QUERY[f], len(all_rows))
        except Exception as e:
            log.warning("guideline search for %s failed (%s)", f, type(e).__name__)
            hits = []
        best: tuple[int, int, int, dict, str] | None = None
        for rank_i, row in enumerate(hits):
            fq = field_quote(row.get("body") or "", FIELD_RE[f])
            if fq:  # strength first, then IN over US, then the full-text rank order
                key = (fq[0], row.get("region") == "IN", -rank_i)
                if best is None or key > best[:3]:
                    best = (*key, row, fq[1])
        if best:
            row = by_id.get(best[3]["id"], best[3])
            fields[f] = FieldRule(field=f, rule_id=row["id"], quote=best[4])
            if row["id"] not in {r.id for r in rules}:
                rules.append(_rule(row))
        else:
            fields[f] = FieldRule(field=f)
    notes = {p.chunk_id: p.us_note for p in parsed if p.us_note}
    rules = [r.model_copy(update={"us_note": notes.get(r.id)}) for r in rules]
    return Retrieval("loaded", q, rules, parsed, fields=fields)
