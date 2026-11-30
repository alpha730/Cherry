"""Clean a fetched guideline page to text and split it into citable chunks.

Pages arrive from Scrapingdog either as HTML or already as Markdown. Both become a list of (heading path, line)
units; units are then packed into chunks of about 300-500 tokens that never cross a top-level section.
"""
import html as H
import re
from dataclasses import dataclass

TARGET_MAX = 480  # tokens per chunk (spec: about 300-500)
TARGET_MIN = 300
TOKENS_PER_WORD = 1.33  # rough English average; no tokenizer needed for sizing

DROP_TAGS = ("script", "style", "noscript", "svg", "header", "footer", "nav", "form", "button", "select", "iframe")
BOILERPLATE = re.compile(r"preferred language|feedback|rate your experience|become a seller today|cookie", re.I)


def tokens(text: str) -> int:
    return round(len(text.split()) * TOKENS_PER_WORD)


def html_to_markdown(page: str) -> str:
    """Minimal HTML -> Markdown-ish text: headings as #-lines, list items as '- ' lines, paragraphs on their own."""
    s = re.sub(r"(?is)<!--.*?-->", " ", page)
    for t in DROP_TAGS:
        s = re.sub(rf"(?is)<{t}\b[^>]*>.*?</{t}>", " ", s)
    s = re.sub(r"(?is)<h([1-6])\b[^>]*>(.*?)</h\1>",
               lambda m: "\n" + "#" * int(m.group(1)) + " " + re.sub(r"<[^>]+>", " ", m.group(2)) + "\n", s)
    s = re.sub(r"(?is)<li\b[^>]*>", "\n- ", s)
    s = re.sub(r"(?is)<br\s*/?>|</(p|div|li|tr|section|article|ul|ol|table|h[1-6])>", "\n", s)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    return H.unescape(s)


def to_lines(page: str) -> list[str]:
    looks_html = bool(re.search(r"(?i)<(html|body|div|p|h[1-6])\b", page[:5000]))
    text = html_to_markdown(page) if looks_html else page
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)            # markdown images
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)          # markdown links -> their text
    lines = []
    for ln in text.splitlines():
        ln = re.sub(r"[ \t ]+", " ", ln).strip()
        if ln and not re.fullmatch(r"[-*_|#\s]+", ln):
            lines.append(ln)
    return lines


@dataclass
class Unit:
    path: tuple[str, ...]  # heading path, e.g. ("Step 2: Creating your first listing", "Titles")
    text: str


def to_units(lines: list[str]) -> list[Unit]:
    stack: list[tuple[int, str]] = []
    units: list[Unit] = []
    for ln in lines:
        m = re.match(r"^(#{1,6})\s+(.*)$", ln)
        if m:
            level, title = len(m.group(1)), m.group(2).strip(" #")
            stack = [(l, t) for l, t in stack if l < level] + [(level, title)]
            continue
        path = tuple(t for _, t in stack if t)
        if any(BOILERPLATE.search(p) for p in path) or BOILERPLATE.search(ln):
            continue
        units.append(Unit(path, ln))
    return units


def _split_long(text: str, limit: int) -> list[str]:
    parts, cur = [], ""
    for sent in re.split(r"(?<=[.!?])\s+", text):
        if cur and tokens(cur + " " + sent) > limit:
            parts.append(cur)
            cur = sent
        else:
            cur = f"{cur} {sent}".strip()
    if cur:
        parts.append(cur)
    out = []
    for p in parts:  # a single sentence longer than the limit: cut by words
        words = p.split()
        step = max(1, int(limit / TOKENS_PER_WORD))
        out += [" ".join(words[i:i + step]) for i in range(0, len(words), step)]
    return out


@dataclass
class Chunk:
    heading: str
    body: str
    tokens: int


def _heading(paths: list[tuple[str, ...]]) -> str:
    """'Section › Sub A, Sub B, Sub C' for the sections a chunk covers (the page title, h1, is left out)."""
    groups: dict[str, list[str]] = {}
    for p in paths:
        rest = p[1:] if len(p) > 1 else p
        if not rest:
            groups.setdefault("General", [])
            continue
        parent, leaf = rest[0], (rest[-1] if len(rest) > 1 else None)
        leaves = groups.setdefault(parent, [])
        if leaf and leaf not in leaves:
            leaves.append(leaf)
    parts = [f"{g} › {', '.join(ls[:4])}{' …' if len(ls) > 4 else ''}" if ls else g for g, ls in groups.items()]
    return "; ".join(parts[:3]) + (" …" if len(parts) > 3 else "")


def chunk_units(units: list[Unit]) -> list[Chunk]:
    chunks: list[Chunk] = []
    cur: list[Unit] = []

    def top(u: Unit) -> str:
        return u.path[1] if len(u.path) > 1 else (u.path[0] if u.path else "")

    def flush() -> None:
        if not cur:
            return
        lines, last = [], None
        for u in cur:  # keep sub-headings in the text: rules depend on them ("### Titles" / "- Maximum 200 characters")
            if u.path and u.path != last:
                lines.append(f"### {u.path[-1]}")
            last = u.path
            lines.append(u.text)
        body = "\n".join(lines)
        heading = _heading([u.path for u in cur])
        chunks.append(Chunk(heading, body, tokens(heading + " " + body)))
        cur.clear()

    for u in units:
        pieces = _split_long(u.text, TARGET_MAX) if tokens(u.text) > TARGET_MAX else [u.text]
        for piece in pieces:
            pu = Unit(u.path, piece)
            size = tokens(" ".join(x.text for x in cur))
            new_section = bool(cur) and top(cur[-1]) != top(pu) and size >= TARGET_MIN // 2
            if cur and (size + tokens(piece) > TARGET_MAX or new_section):
                flush()
            cur.append(pu)
    flush()
    # merge a too-small tail into the previous chunk when it still fits
    merged: list[Chunk] = []
    for c in chunks:
        if merged and c.tokens < 60 and merged[-1].tokens + c.tokens <= TARGET_MAX + 40:
            p = merged[-1]
            body = p.body + "\n" + c.body
            heading = p.heading if c.heading in p.heading else f"{p.heading}; {c.heading}"
            merged[-1] = Chunk(heading, body, tokens(heading + " " + body))
        else:
            merged.append(c)
    return merged


def page_title(page: str) -> str | None:
    m = re.search(r"(?is)<title[^>]*>(.*?)</title>", page)
    if m:
        return H.unescape(re.sub(r"\s+", " ", m.group(1))).strip() or None
    m = re.search(r"(?m)^#\s+(.+)$", page)
    return m.group(1).strip() if m else None


def chunk_page(page: str) -> list[Chunk]:
    return chunk_units(to_units(to_lines(page)))
