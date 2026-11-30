"""Seller questions on the Fix tab: merge duplicates into one answerable question per attribute.

The fixer's model asks free-text questions and code adds "What is your product's <spec>?" for every missing spec,
so the same attribute is often asked twice ("warranty period and type" + "Warranty Type"). Questions are grouped by
their topic (the attribute's head words, e.g. "warranty", "battery"); the merged question names the facets asked
("Warranty: period and type?"). Answers are typed by the seller; nothing here invents a value.
"""
import re

from app.schemas.analysis import OpenQuestion, SellerAnswer

# facet words -> how the merged question names them (order = display order)
FACETS = {"number": "how many", "count": "how many", "quantity": "how many", "many": "how many",
          "period": "period", "duration": "period", "length": "period", "type": "type", "size": "size"}
FACET_ORDER = ["how many", "period", "type", "size"]
NOT_HEAD = set(FACETS) | {"of", "for", "the", "a", "an", "and", "product", "products", "item", "your", "per",
                          "required", "needed", "included"}
CODE_Q = re.compile(r"^what is your product'?s (.+?)\?", re.I)


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def _stem(w: str) -> str:
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def _facets(text: str) -> set[str]:
    t = (text or "").lower()
    out = {FACETS[w] for w in _words(t) if w in FACETS}
    if "how many" in t:
        out.add("how many")
    return out


def slug(text: str) -> str:
    return "q-" + "-".join(_words(text))[:48].strip("-")


def merge_questions(texts: list[str]) -> list[OpenQuestion]:
    """One OpenQuestion per topic. Topics come from the code questions' spec names; a free-text question joins a
    topic when it names all of that topic's head words. Other free-text questions stay as they are (exact repeats
    dropped)."""
    texts = [t.strip() for t in texts if t and t.strip()]
    topics: dict[str, dict] = {}  # head key -> {label, stems, facets, sources}
    for t in texts:
        m = CODE_Q.match(t)
        if not m:
            continue
        name = m.group(1).strip()
        head = [w for w in _words(name) if w not in NOT_HEAD]
        if not head:
            continue
        key = " ".join(_stem(w) for w in head)
        tp = topics.setdefault(key, {"label": " ".join(head), "stems": {_stem(w) for w in head}, "facets": set(),
                                     "sources": []})
        tp["facets"] |= _facets(name)
        tp["sources"].append(t)
    loose: list[str] = []
    for t in texts:
        if CODE_Q.match(t) and any(t in tp["sources"] for tp in topics.values()):
            continue
        stems = {_stem(w) for w in _words(t)}
        hit = next((tp for tp in topics.values() if tp["stems"] <= stems), None)
        if hit:
            hit["facets"] |= _facets(t)
            hit["sources"].append(t)
        elif not any(re.sub(r"\W+", " ", t.lower()) == re.sub(r"\W+", " ", x.lower()) for x in loose):
            loose.append(t)
    out: list[OpenQuestion] = []
    for tp in topics.values():
        label = tp["label"][:1].upper() + tp["label"][1:]
        facets = [f for f in FACET_ORDER if f in tp["facets"]]
        q = f"{label}: {' and '.join(facets)}?" if facets else f"{label}?"
        out.append(OpenQuestion(id=slug(tp["label"]), topic=label, question=q,
                                kind="number" if facets == ["how many"] else "text", asked_as=tp["sources"]))
    for t in loose:
        out.append(OpenQuestion(id=slug(t), topic=None, question=t,
                                kind="number" if re.match(r"^how many\b", t, re.I) else "text", asked_as=[t]))
    return out


NUMBER = re.compile(r"^\d{1,6}(?:\.\d{1,3})?$")


def clean_answer(q: OpenQuestion, raw: str | None) -> str | None:
    """The seller's typed answer, trimmed; None when empty. Raises ValueError for a number question that is not a
    plain number."""
    v = (raw or "").strip()
    if not v:
        return None
    if len(v) > 200:
        raise ValueError(f"{q.question} — keep the answer under 200 characters")
    if q.kind == "number" and not NUMBER.match(v):
        raise ValueError(f"{q.question} — enter a number")
    return v


def question_id_for_spec(name: str) -> str:
    """The id the merged question for a missing spec gets (so a typed answer can fill that spec)."""
    return merge_questions([f"What is your product's {name}?"])[0].id


def answer_text(a: SellerAnswer) -> str:
    """How a typed answer is given to the fixer (as a seller-provided fact, like the USP)."""
    return f"{a.topic or a.question.rstrip('?')}: {a.value}"
