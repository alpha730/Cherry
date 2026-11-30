import pytest

from app.pipeline.agent import check_quotes
from app.pipeline.links import LinkError, classify
from app.pipeline.personas import default_price_band, validate
from app.schemas.agent import CandidateReason, CategoryOutput, PersonaDraft
from app.schemas.product import CompactRecord
from app.scrapingdog.normalize import parse_inr


@pytest.mark.parametrize("link,expected", [
    ("https://www.amazon.in/Some-Name/dp/B0ABCDEFGH/ref=sr_1_1?x=1", ("asin", "B0ABCDEFGH")),
    ("amazon.in/gp/product/B0ABCDEFGH", ("asin", "B0ABCDEFGH")),
    ("https://m.amazon.in/dp/b0abcdefgh", ("asin", "B0ABCDEFGH")),
    ("https://amzn.in/d/abc123X", ("short", "https://amzn.in/d/abc123X")),
])
def test_link_classify(link, expected):
    assert classify(link) == expected


@pytest.mark.parametrize("bad", ["", "https://www.flipkart.com/p/itm123", "https://www.amazon.com/dp/B0ABCDEFGH",
                                 "https://www.amazon.in/s?k=mixer", "https://example.com/dp/B0ABCDEFGH"])
def test_link_rejects(bad):
    with pytest.raises(LinkError):
        classify(bad)


def test_parse_inr_handles_indian_separators():
    assert parse_inr("₹36,047") == 36047
    assert parse_inr("₹1,599.00 with 59 percent savings") == 1599
    assert parse_inr("₹1,23,456") == 123456


def _draft(q, budget=1500, style="short_keyword"):
    return PersonaDraft(name="n", age_band="25-34", city_tier="Tier 2", budget_inr=budget, priorities=["a"],
                        deal_breakers=["b"], expertise="novice", query_style=style, query=q)


def test_persona_validation_catches_each_rule():
    cat = CategoryOutput(category="mixer grinder", seed_keywords=["mixer", "grinder", "juicer"])
    drafts = [_draft("mixer grinder 750 watt", 1500), _draft("mixer grinder 750 watt copper", 5000),
              _draft("best longway mixer", 1200), _draft("pressure cooker 5l", 1300)] + \
             [_draft(f"q{i} w{i} mixer", 1000 + i * 100, "hinglish") for i in range(4)]
    errs = " | ".join(validate(drafts, lo=900, hi=2500, category=cat, brand_terms=["longway"]))
    assert "outside" in errs and "starts like" in errs and "brand 'longway'" in errs and "category" in errs


def test_price_band_from_real_prices():
    assert default_price_band([1599, 899, 2499, 0]) == (899, 2499)
    assert default_price_band([1599]) is None


def test_quote_check():
    recs = {"A": CompactRecord(asin="A", title="T", price=1599, stars=4.0, review_count=2380, key_bullets=["3 jars"])}
    qc = check_quotes([CandidateReason(asin="A", reason="r", quoted_values=["₹1,599", "2380", "5 jars"])], recs)
    assert qc["A"]["verified"] == ["₹1,599", "2380"] and qc["A"]["unverified"] == ["5 jars"]


def test_money_accepts_float_int_and_text():
    from app.scrapingdog.normalize import money
    assert money(773.75) == 774 and money(1599) == 1599 and money("₹3,939") == 3939 and money(None) is None


def test_reason_ok_requires_all_quotes_in_own_record():
    from app.pipeline.agent import reason_ok, unverified_quotes
    recs = {"A": CompactRecord(asin="A", title="T", price=1599, stars=4.0, review_count=2380),
            "B": CompactRecord(asin="B", title="U", price=999)}
    assert reason_ok(CandidateReason(asin="A", reason="r", quoted_values=["1599", "4.0"]), recs)
    assert not reason_ok(CandidateReason(asin="A", reason="r", quoted_values=["1599", "999"]), recs)  # 999 is B's
    assert not reason_ok(CandidateReason(asin="A", reason="r", quoted_values=[]), recs)  # must quote something
    assert unverified_quotes(["₹999", "3 jars"], list(recs.values())) == ["3 jars"]


def test_market_filter_keeps_category_titles_within_band():
    from app.scrapingdog.normalize import category_words, market_context
    raw = {"shopping_results": [
        {"title": "Bajaj Mixer Grinder 750W", "price": "₹2,499"},
        {"title": "Prestige Mixer Grinder 3 Jars", "price": "₹3,100"},
        {"title": "KitchenAid Stand Mixer", "price": "₹36,047"},            # no 'grinder'
        {"title": "Commercial Mixer Grinder 2HP", "price": "₹18,000"},     # > 3x median
        {"title": "Mini mixer grinder", "price": "₹400"},                   # < 0.3x median
    ]}
    m = market_context(raw, "mixer grinder", words=category_words("mixer grinder"), amazon_median=2000)
    assert (m.offer_count, m.kept_count, m.band_low, m.band_high) == (5, 2, 600, 6000)
    assert (m.min, m.max) == (2499, 3100)


def test_validate_query_word_limit_brand_category():
    from app.pipeline.personas import validate_query
    cat = CategoryOutput(category="pressure cooker", seed_keywords=["cooker", "induction cooker"])
    assert validate_query("induction pressure cooker 5 litre", category=cat, brand_terms=["pigeon"]) == []
    probs = " ".join(validate_query("mujhe ek naya induction cooker kharidna hai jo gas par bhi chale",
                                    category=cat, brand_terms=[]))
    assert "max 8" in probs
    assert "brand" in " ".join(validate_query("pigeon cooker", category=cat, brand_terms=["pigeon"]))
    assert "category" in " ".join(validate_query("cheap kitchen item", category=cat, brand_terms=[]))
