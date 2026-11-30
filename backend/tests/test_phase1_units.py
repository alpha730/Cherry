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
