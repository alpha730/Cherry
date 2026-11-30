"""Guideline RAG units: chunking, query, citations, rule parsing/validation, empty-table fallback, credit table."""
import logging

import httpx

from app.guidelines.chunk import TARGET_MAX, chunk_page, tokens
from app.guidelines.retrieve import NOT_LOADED, build_query, retrieve
from app.guidelines.rules import enforce, parse_rules, violations
from app.pipeline.fixer import attach_citations
from app.schemas.analysis import FixChange, RuleCitationLLM
from app.scrapingdog.client import ScrapingdogClient
from tests.conftest import MemorySDStore

# Test fixture text, shaped like the public Amazon pages the ingest reads (Markdown variant).
PAGE = """# How to sell on Amazon
## Step 2: Creating your first listing
A well-structured listing is the heart of success.
### Titles
- Maximum 200 characters (including spaces).
- Avoid ALL CAPS, special characters, and promotional phrases like “Best” or “Cheapest.”
### Bullet points (About this item)
- Use up to 5 bullet points.
- Keep each bullet under 250 characters.
## Step 3: Fees
""" + ("Referral fees depend on the category and the selling price of the product. " * 60)


def rows_from(page: str, key: str = "aa", region: str = "IN") -> list[dict]:
    return [{"id": f"{region}-{key}-{i:02d}", "region": region, "source_key": key, "source_url": f"https://x/{key}",
             "source_title": "t", "heading": c.heading, "body": c.body, "fetched_at": "2026-12-01T00:00:00+00:00"}
            for i, c in enumerate(chunk_page(page))]


def test_chunks_keep_headings_and_size():
    ch = chunk_page(PAGE)
    assert len(ch) >= 2
    assert all(c.tokens <= TARGET_MAX + 60 for c in ch)
    first = ch[0]
    assert "### Titles" in first.body and "Maximum 200 characters" in first.body
    assert "Creating your first listing" in first.heading
    assert tokens("one two three") == 4


def test_html_page_is_cleaned():
    html = "<html><head><title>List products</title><script>x=1</script></head><body><nav>menu</nav>" \
           "<h2>Create a new listing</h2><ol><li>Title</li><li>200 characters max, capitalize the first letter</li></ol>" \
           "<footer>© Amazon</footer></body></html>"
    ch = chunk_page(html)
    assert len(ch) == 1 and "200 characters max" in ch[0].body
    assert "menu" not in ch[0].body and "x=1" not in ch[0].body and "©" not in ch[0].body


def test_query_has_category_fields_and_reasons_only_words():
    q = build_query("Home & Kitchen › Kettles", ["title", "bullets"],
                    ["Your product has 1 images, while the median is 8 images"])
    terms = q.split(" | ")
    for t in ("kitchen", "kettles", "title", "bullet", "images"):
        assert t in terms
    assert all(t.isalnum() for t in terms)  # nothing that could break or inject into to_tsquery
    assert "the" not in terms and "your" not in terms


def test_parse_rules_from_text_not_hardcoded():
    rules = {r.key: r for r in parse_rules(rows_from(PAGE))}
    assert rules["title_max_chars"].value == 200
    assert rules["bullet_max_count"].value == 5
    assert rules["bullet_max_chars"].value == 250
    assert rules["no_all_caps"].value is True
    assert rules["banned_words"].value == ["Best", "Cheapest"]
    # a different number in the text gives a different rule: nothing is hardcoded
    rules2 = {r.key: r for r in parse_rules(rows_from(PAGE.replace("Maximum 200", "Maximum 150")))}
    assert rules2["title_max_chars"].value == 150


def test_unparseable_rule_is_skipped_and_logged(caplog):
    page = "# P\n## Notes\n- Around 80 characters is a good length for anything.\n"
    with caplog.at_level(logging.INFO):
        rules = parse_rules(rows_from(page))
    assert not [r for r in rules if r.key.endswith("_max_chars")]
    assert any("not parsed" in m for m in caplog.messages)


def test_in_rule_wins_over_us_and_us_becomes_note():
    us = rows_from(PAGE.replace("Maximum 200", "Maximum 250"), key="us", region="US")
    rules = {r.key: r for r in parse_rules(rows_from(PAGE) + us)}
    assert rules["title_max_chars"].value == 200 and rules["title_max_chars"].region == "IN"
    assert "250" in (rules["title_max_chars"].us_note or "")


def test_validator_catches_overlong_title_and_enforce_fixes_it():
    rules = parse_rules(rows_from(PAGE))
    long_title = "Stainless Steel Electric Kettle 1.5 L " + "with auto shut-off and boil-dry protection " * 6
    found = violations(long_title, ["A good bullet that is long enough to keep."], rules)
    assert any(f == "title" and r.key == "title_max_chars" for f, r, _ in found)
    t, b, fixes = enforce(long_title, ["A good bullet that is long enough to keep."], rules)
    assert len(t) <= 200 and not violations(t, b, rules)
    assert any(f.rule_id.startswith("IN-aa-") and "shortened" in f.action for f in fixes)


def test_enforce_removes_promo_words_and_shouting_but_keeps_sellers_own_caps():
    rules = parse_rules(rows_from(PAGE))
    t, _, fixes = enforce("Best PREMIUM Kettle with LED light", [], rules, allowed="LED indicator")
    assert "Best" not in t and "PREMIUM" not in t and "Premium" in t and "LED" in t
    assert {f.action.split(" ")[0] for f in fixes} == {"removed", "changed"}


def _changes():
    return [FixChange(id="title", label="Title", after="T"), FixChange(id="bullet:0", label="Bullet 1", after="B"),
            FixChange(id="search_terms", label="Backend search terms", after="s")]


async def _loaded():
    rows = rows_from(PAGE)

    class Store:
        async def all_chunks(self):
            return rows

        async def search(self, q, k):
            return rows[:k]
    return await retrieve("kitchen", ["title"], [], store=Store())


async def test_unknown_citation_is_dropped_and_change_marked():
    gl = await _loaded()
    real = sorted(gl.ids)[0]
    cites = [RuleCitationLLM(change="title", rule_ids=[real, "IN-made-up-99"]),
             RuleCitationLLM(change="bullet:1", rule_ids=["US-nope-01"])]
    out, dropped = attach_citations(_changes(), cites, gl, [])
    by = {c.id: c for c in out}
    assert by["title"].rule_ids == [real] and by["title"].rule_note is None
    assert by["bullet:0"].rule_ids == [] and by["bullet:0"].rule_note == "no rule found"
    assert by["search_terms"].rule_note == "no rule found"
    assert set(dropped) == {"IN-made-up-99", "US-nope-01"}


async def test_fix_still_works_with_empty_guideline_table():
    class Empty:
        async def all_chunks(self):
            return []

        async def search(self, q, k):
            raise AssertionError("must not search an empty table")

    class Missing:  # migration not run yet: the RPC/table does not exist
        async def all_chunks(self):
            raise RuntimeError("relation public.guideline_chunks does not exist")

        async def search(self, q, k):
            raise RuntimeError("missing")

    for store in (Empty(), Missing()):
        gl = await retrieve("kitchen", ["title", "bullets"], ["few images"], store=store)
        assert gl.status == "not_loaded" and gl.note == NOT_LOADED and gl.rules == [] and gl.parsed == []
        t, b, fixes = enforce("BEST KETTLE EVER " + "x" * 300, ["b" * 400], gl.parsed)
        assert fixes == [] and t.startswith("BEST")  # no rules loaded: nothing is changed by the rule step
        out, dropped = attach_citations(_changes(), [RuleCitationLLM(change="title", rule_ids=["IN-x-01"])], gl, [])
        assert all(c.rule_ids == [] and c.rule_note == "guidelines not loaded" for c in out) and dropped == ["IN-x-01"]


async def test_js_rendered_scrape_is_logged_as_10_credits_plain_as_1():
    def handler(req):
        return httpx.Response(200, text="<html><body><p>hello</p></body></html>")

    store = MemorySDStore()

    async def no_sleep(_):
        return None
    c = ScrapingdogClient(store, http=httpx.AsyncClient(transport=httpx.MockTransport(handler)), sleep=no_sleep)
    r_dyn = await c.call("scrape", {"url": "https://example.org/a", "dynamic": "true"}, use_cache=False)
    r_plain = await c.call("scrape", {"url": "https://example.org/b"}, use_cache=False)
    assert (r_dyn.credits, r_plain.credits) == (10, 1)
    assert [x.credits for x in store.calls] == [10, 1]
