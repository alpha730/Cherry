"""Hard rules parsed from the fetched guideline text (never hardcoded), and a validator/enforcer for the rewrite.

Parsed keys: title_max_chars, bullet_max_chars, bullet_max_count, description_max_chars, no_all_caps, banned_words.
Each parsed rule keeps the chunk ID and the sentence it came from. A line that looks like a numeric rule but does not
match a known pattern is skipped and logged. When IN and US text disagree on a key, the IN rule wins and the US rule
becomes a note.
"""
import logging
import re
from dataclasses import dataclass

from app.schemas.analysis import ParsedRule, RuleFix

log = logging.getLogger(__name__)

FIELD_WORDS = {"title": r"\btitles?\b", "bullet": r"\bbullet(?:s| points?)?\b|\babout this item\b",
               "description": r"\b(?:product )?descriptions?\b"}
NUM_CHARS = re.compile(
    r"(?:(?:max(?:imum)?|up to|upto|no more than|not (?:more|longer) than|limit(?:ed)? to|under)\s*(?:of\s*)?(\d{2,4})\s*characters?"
    r"|(\d{2,4})\s*characters?\s*(?:max(?:imum)?|or (?:less|fewer)|limit))", re.I)
BULLET_COUNT = re.compile(r"(?:up to|upto|max(?:imum)?(?: of)?|no more than)\s*(\d{1,2})\s*bullet", re.I)
ALL_CAPS = re.compile(r"\b(?:avoid|no|don'?t use|do not use|never use)\b[^.\n]{0,40}\ball[- ]caps\b", re.I)
PROMO = re.compile(r"promotional[^.\n]{0,60}?(?:like|such as|e\.g\.)\s*((?:[“\"'‘][^”\"'’]{2,25}[”\"'’](?:\s*(?:,|or|and)\s*)?)+)", re.I)
QUOTED = re.compile(r"[“\"'‘]([^”\"'’]{2,25})[”\"'’]")


@dataclass
class Line:
    chunk_id: str
    region: str
    heading: str  # nearest "### " heading inside the chunk (or the chunk heading)
    prev: str
    text: str


def _lines(chunk_id: str, region: str, heading: str, body: str) -> list[Line]:
    out, cur_h, prev = [], heading, ""
    for raw in body.splitlines():
        t = raw.strip(" -*•\t")
        if not t:
            continue
        if raw.startswith("### "):
            cur_h, prev = raw[4:].strip(), ""
            continue
        out.append(Line(chunk_id, region, cur_h, prev, t))
        prev = t
    return out


def _field_of(ln: Line) -> str | None:
    """Which listing field a rule line is about: the line itself, else the line just above it (a label such as
    'Title' in '1. / Title / 200 characters max'), else its section heading."""
    for ctx in (ln.text, ln.prev, ln.heading):
        hits = [f for f, rx in FIELD_WORDS.items() if re.search(rx, ctx, re.I)]
        if len(hits) == 1:
            return hits[0]
        if hits:
            m = min(hits, key=lambda f: re.search(FIELD_WORDS[f], ctx, re.I).start())
            return m
    return None


def parse_rules(chunks: list[dict]) -> list[ParsedRule]:
    """chunks: rows with id, region, heading, body."""
    found: list[ParsedRule] = []
    for c in chunks:
        for ln in _lines(c["id"], c["region"], c.get("heading") or "", c["body"]):
            field = _field_of(ln)
            m = NUM_CHARS.search(ln.text)
            if m and field:
                n = int(m.group(1) or m.group(2))
                found.append(ParsedRule(key=f"{field}_max_chars", value=n, region=ln.region, chunk_id=ln.chunk_id,
                                        evidence=ln.text[:240]))
            elif re.search(r"\d{2,4}\s*characters?", ln.text, re.I):
                log.info("guideline rule not parsed (no field or pattern) in %s: %s", ln.chunk_id, ln.text[:160])
            m = BULLET_COUNT.search(ln.text)
            if m:
                found.append(ParsedRule(key="bullet_max_count", value=int(m.group(1)), region=ln.region,
                                        chunk_id=ln.chunk_id, evidence=ln.text[:240]))
            if ALL_CAPS.search(ln.text):
                found.append(ParsedRule(key="no_all_caps", value=True, region=ln.region, chunk_id=ln.chunk_id,
                                        evidence=ln.text[:240]))
            m = PROMO.search(ln.text)
            if m:
                words = [w.strip(" .,") for w in QUOTED.findall(m.group(1)) if w.strip(" .,")]
                if words:
                    found.append(ParsedRule(key="banned_words", value=words, region=ln.region, chunk_id=ln.chunk_id,
                                            evidence=ln.text[:240]))
                else:
                    log.info("guideline promo rule not parsed in %s: %s", ln.chunk_id, ln.text[:160])
    return merge_regions(found)


def merge_regions(rules: list[ParsedRule]) -> list[ParsedRule]:
    """One rule per key. IN beats US; a different US value is kept as a note. Within a region the strictest wins
    (smallest max); banned words are united."""
    out: list[ParsedRule] = []
    for key in dict.fromkeys(r.key for r in rules):
        same = [r for r in rules if r.key == key]
        by_region = {reg: [r for r in same if r.region == reg] for reg in ("IN", "US")}

        def pick(rs: list[ParsedRule]) -> ParsedRule | None:
            if not rs:
                return None
            if key == "banned_words":
                words = list(dict.fromkeys(w for r in rs for w in r.value))  # type: ignore[union-attr]
                return rs[0].model_copy(update={"value": words})
            if isinstance(rs[0].value, bool):
                return rs[0]
            return min(rs, key=lambda r: r.value)  # type: ignore[arg-type,return-value]

        inr, usr = pick(by_region["IN"]), pick(by_region["US"])
        chosen = inr or usr
        if chosen is None:
            continue
        if inr and usr and inr.value != usr.value:
            chosen = chosen.model_copy(update={"us_note": f"US guideline says {usr.value} ({usr.chunk_id}); the India rule is used."})
        out.append(chosen)
    return out


def rule_map(rules: list[ParsedRule]) -> dict[str, ParsedRule]:
    return {r.key: r for r in rules}


def _shout_words(text: str, allowed: str) -> list[str]:
    """ALL-CAPS words of 5+ letters that the seller's own data does not already spell that way (keeps acronyms/brands)."""
    return [w for w in re.findall(r"\b[A-Z][A-Z0-9-]{4,}\b", text) if w not in allowed]


def _cut(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit + 1]
    cut = cut[:cut.rfind(" ")] if " " in cut else text[:limit]
    return cut.rstrip(" ,;:-–—|/")


def violations(title: str, bullets: list[str], rules: list[ParsedRule], allowed: str = "") -> list[tuple[str, ParsedRule, str]]:
    """(field, rule, what is wrong). Empty when the text obeys every parsed rule."""
    r = rule_map(rules)
    out: list[tuple[str, ParsedRule, str]] = []
    fields = [("title", title)] + [(f"bullet:{i + 1}", b) for i, b in enumerate(bullets)]
    if "title_max_chars" in r and len(title) > int(r["title_max_chars"].value):  # type: ignore[arg-type]
        out.append(("title", r["title_max_chars"], f"{len(title)} characters > {r['title_max_chars'].value}"))
    if "bullet_max_chars" in r:
        for f, t in fields[1:]:
            if len(t) > int(r["bullet_max_chars"].value):  # type: ignore[arg-type]
                out.append((f, r["bullet_max_chars"], f"{len(t)} characters > {r['bullet_max_chars'].value}"))
    if "bullet_max_count" in r and len(bullets) > int(r["bullet_max_count"].value):  # type: ignore[arg-type]
        out.append(("bullets", r["bullet_max_count"], f"{len(bullets)} bullets > {r['bullet_max_count'].value}"))
    if "no_all_caps" in r:
        for f, t in fields:
            if (t.isupper() and len(re.sub(r"[^A-Za-z]", "", t)) >= 8) or _shout_words(t, allowed):
                out.append((f, r["no_all_caps"], "ALL CAPS"))
    if "banned_words" in r:
        for f, t in fields:
            for w in r["banned_words"].value:  # type: ignore[union-attr]
                if re.search(rf"\b{re.escape(w)}\b", t, re.I) and not re.search(rf"\b{re.escape(w)}\b", allowed, re.I):
                    out.append((f, r["banned_words"], f"promotional word “{w}”"))
    return out


def enforce(title: str, bullets: list[str], rules: list[ParsedRule], allowed: str = "") -> tuple[str, list[str], list[RuleFix]]:
    """Make the rewrite obey the parsed rules (remove promo words, de-shout, cut to length, drop extra bullets)."""
    r = rule_map(rules)
    fixes: list[RuleFix] = []
    bullets = list(bullets)

    def apply(field: str, text: str) -> str:
        if "banned_words" in r:
            for w in r["banned_words"].value:  # type: ignore[union-attr]
                rx = rf"\b{re.escape(w)}\b"
                if re.search(rx, text, re.I) and not re.search(rx, allowed, re.I):
                    text = re.sub(r"\s{2,}", " ", re.sub(rx, "", text, flags=re.I)).strip(" ,;:-")
                    fixes.append(RuleFix(field=field, rule_id=r["banned_words"].chunk_id, rule=r["banned_words"].evidence,
                                         action=f"removed promotional word “{w}”"))
        if "no_all_caps" in r:
            if text.isupper() and len(re.sub(r"[^A-Za-z]", "", text)) >= 8:
                text = text.title()
                fixes.append(RuleFix(field=field, rule_id=r["no_all_caps"].chunk_id, rule=r["no_all_caps"].evidence,
                                     action="changed ALL CAPS text to title case"))
            for w in _shout_words(text, allowed):
                text = re.sub(rf"\b{re.escape(w)}\b", w.capitalize(), text)
                fixes.append(RuleFix(field=field, rule_id=r["no_all_caps"].chunk_id, rule=r["no_all_caps"].evidence,
                                     action=f"changed “{w}” to “{w.capitalize()}”"))
        key = "title_max_chars" if field == "title" else "bullet_max_chars"
        if key in r and len(text) > int(r[key].value):  # type: ignore[arg-type]
            n = int(r[key].value)  # type: ignore[arg-type]
            text = _cut(text, n)
            fixes.append(RuleFix(field=field, rule_id=r[key].chunk_id, rule=r[key].evidence, action=f"shortened to {len(text)} characters (max {n})"))
        return text

    title = apply("title", title)
    bullets = [apply(f"bullet:{i + 1}", b) for i, b in enumerate(bullets)]
    if "bullet_max_count" in r and len(bullets) > int(r["bullet_max_count"].value):  # type: ignore[arg-type]
        n = int(r["bullet_max_count"].value)  # type: ignore[arg-type]
        fixes.append(RuleFix(field="bullets", rule_id=r["bullet_max_count"].chunk_id, rule=r["bullet_max_count"].evidence,
                             action=f"kept the first {n} bullets"))
        bullets = bullets[:n]
    return title, bullets, fixes
