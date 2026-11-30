"""Guideline RAG units: chunking, query, citations, rule parsing/validation, empty-table fallback, credit table."""
import logging

import httpx
import pytest

from app.guidelines.chunk import TARGET_MAX, chunk_page, tokens
from app.guidelines.retrieve import FIELD_RE, NOT_LOADED, build_query, field_quote, retrieve
from app.guidelines.rules import enforce, parse_rules, violations
from app.pipeline.fixer import attach_citations
from app.schemas.analysis import FixChange, RuleCitationLLM
from app.scrapingdog.budget import CreditCap, CreditCapReached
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


async def test_each_field_cites_its_own_section_and_unknown_citations_are_dropped():
    gl = await _loaded()
    cites = [RuleCitationLLM(change="title", rule_ids=["IN-made-up-99"]),
             RuleCitationLLM(change="bullet:1", rule_ids=["US-nope-01"])]
    out, dropped = attach_citations(_changes(), cites, gl, [])
    by = {c.id: c for c in out}
    assert by["title"].rule_ids and by["title"].rule_quote.startswith("Titles\n- Maximum 200 characters")
    assert by["bullet:0"].rule_ids and by["bullet:0"].rule_quote.startswith("Bullet points (About this item)")
    assert "Titles" not in by["bullet:0"].rule_quote  # the bullet change quotes the bullet section, not the title one
    # no chunk names search terms: no generic chunk is cited
    assert by["search_terms"].rule_ids == [] and by["search_terms"].rule_note == "no specific rule found"
    assert by["search_terms"].rule_quote is None
    assert set(dropped) == {"IN-made-up-99", "US-nope-01"}
    assert {f.field: bool(f.rule_id) for f in gl.fields.values()} == {
        "title": True, "bullets": True, "description": False, "search_terms": False, "attributes": False}


def test_field_quote_prefers_a_section_then_a_labelled_item_then_a_sentence():
    rx = FIELD_RE["title"]
    assert field_quote("### Titles\n- Max 200 characters.\n### Images\n- White", rx) == (3, "Titles\n- Max 200 characters.")
    assert field_quote("1.\nTitle\n200 characters max, capitalize the first letter of every word\n2.", rx) == (
        2, "Title: 200 characters max, capitalize the first letter of every word")
    assert field_quote("- Keyword stuffing: overloading titles with keywords.", rx) == (
        1, "- Keyword stuffing: overloading titles with keywords.")
    assert field_quote("Fees depend on the category.", rx) is None
    st = FIELD_RE["search_terms"]  # ads text about "search results" / "keywords" is not a search-terms rule
    assert field_quote("Ads appear in search results. Find which keywords drive sales.", st) is None
    assert field_quote("Add backend keywords in Search Terms.", st)[0] == 1


async def test_field_pick_prefers_the_stronger_mention_then_in_over_us():
    rows = [{"id": "US-a-00", "region": "US", "source_key": "a", "source_url": "u", "heading": "h",
             "body": "### Titles\n- Keep it short.", "fetched_at": "f"},
            {"id": "IN-b-00", "region": "IN", "source_key": "b", "source_url": "u", "heading": "h",
             "body": "- Do not stuff titles with keywords.", "fetched_at": "f"},
            {"id": "IN-c-00", "region": "IN", "source_key": "c", "source_url": "u", "heading": "h",
             "body": "### Titles\n- Maximum 200 characters.", "fetched_at": "f"}]

    class Store:
        async def all_chunks(self):
            return rows

        async def search(self, q, k):
            return rows[:k]  # US first in rank order
    gl = await retrieve("kitchen", ["title"], [], store=Store())
    assert gl.fields["title"].rule_id == "IN-c-00"  # section beats sentence; IN beats a US section of equal strength
    assert "IN-c-00" in gl.ids  # the cited chunk is in the rules the chip can show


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


def _client(costs: list[int] | None):
    """Mock Scrapingdog: /scrape returns HTML; /account reports requestUsed growing by the next cost (None = down)."""
    used = {"n": 1000}
    pending = list(costs or [])

    def handler(req):
        if req.url.path.endswith("/account"):
            if costs is None:
                return httpx.Response(503, text="down")
            return httpx.Response(200, json={"requestUsed": used["n"]})
        used["n"] += pending.pop(0) if pending else 0
        return httpx.Response(200, text="<html><body><p>hello</p></body></html>")

    store = MemorySDStore()

    async def no_sleep(_):
        return None
    return ScrapingdogClient(store, http=httpx.AsyncClient(transport=httpx.MockTransport(handler)), sleep=no_sleep), store


async def test_scrape_cost_is_measured_from_account_usage():
    c, store = _client([10, 1])  # an Amazon page (10, even with dynamic=false), then a PDF (1)
    r1 = await c.call("scrape", {"url": "https://sell.amazon.in/x", "dynamic": "false"}, use_cache=False)
    r2 = await c.call("scrape", {"url": "https://m.media-amazon.com/a.pdf"}, use_cache=False)
    assert (r1.credits, r2.credits) == (10, 1)
    assert [x.credits for x in store.calls] == [10, 1]  # the credit meter shows the real cost


async def test_scrape_cost_falls_back_to_10_when_usage_check_fails():
    c, store = _client(None)
    r_plain = await c.call("scrape", {"url": "https://example.org/b"}, use_cache=False)
    r_dyn = await c.call("scrape", {"url": "https://example.org/a", "dynamic": "true"}, use_cache=False)
    assert (r_plain.credits, r_dyn.credits) == (10, 10)


def test_credit_cap_stops_before_a_call_that_could_exceed_it():
    cap = CreditCap(15)
    assert cap.reserve("scrape", "a") == 10
    cap.spend("a", 10)
    with pytest.raises(CreditCapReached):
        cap.reserve("scrape", "b")  # 10 + 10 > 15: refused before sending
    assert CreditCap(1).reserve("amazon_product") == 1


async def test_ingest_never_calls_scrapingdog_past_the_cap(monkeypatch):
    import app.guidelines.ingest as ing

    class Q:  # empty guideline table and empty api_cache: every source would need a fresh fetch
        def __getattr__(self, _):
            return lambda *a, **k: self

        async def execute(self):
            return type("R", (), {"data": []})()

    class DB:
        def table(self, _):
            return Q()

    async def fake_db():
        return DB()

    class NoCalls:
        async def call(self, *a, **k):
            raise AssertionError("Scrapingdog must not be called past the cap")

    monkeypatch.setattr(ing, "get_service_client", fake_db)
    monkeypatch.setattr(ing, "get_scrapingdog", lambda: NoCalls())
    rep = await ing.ingest(force=True, max_credits=5)  # < 10: not even one scrape fits
    assert rep.credits == 0 and rep.sources[0].status == "capped" and len(rep.sources) == 1
