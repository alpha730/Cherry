from app.pipeline.fixer import (
    accepted_text,
    advice_cards,
    banned_hits,
    build_changes,
    projected,
    remove_span,
    split_rates,
)
from app.schemas.analysis import EvidenceRow, FixAttribute, ListingFix, RerunDecision, ScoreRates


def test_banned_words_competitors_superlatives_health():
    brands = ["Prestige", "Bajaj"]
    assert set(banned_hits("Best mixer, better than Prestige, No. 1 in India", brands)) >= {"Best", "Prestige", "No. 1"}
    assert banned_hits("100% safe and germ-free blades", brands)
    own = "Special Features: Adjustable Speed Control, Auto Shut Off, Safety Lock"
    assert banned_hits("Safety lock lid, 750W copper motor, 3 jars", brands, own) == []  # in the seller's own data
    assert banned_hits("Ensure safe operation with auto shut-off", brands, own) == ["safe"]
    assert banned_hits("Operate safely with the shock-proof body", brands, own) == ["safely", "shock-proof"]


def test_remove_span_tidies_separators():
    assert remove_span("750W Motor | Germ-free blades | 3 Jars", "Germ-free blades") == "750W Motor | 3 Jars"


def _fix():
    return ListingFix(title="New title", bullets=["B1 new", "B2 new"],
                      attributes=[FixAttribute(name="Voltage", value="230 Volts", source="product_information:Voltage")],
                      search_terms=["mixer grinder 750w"])


def test_copy_text_contains_only_accepted_changes():
    ch = build_changes("Old title", ["B1 old", "B2 old", "B3 old"], _fix())
    assert [c.id for c in ch] == ["title", "bullet:0", "bullet:1", "attr:Voltage", "search_terms"]
    txt = accepted_text("Old title", ["B1 old", "B2 old", "B3 old"], ch, ["bullet:1", "attr:Voltage"])
    assert "Old title" in txt and "New title" not in txt
    assert "- B1 old" in txt and "- B2 new" in txt and "- B3 old" in txt and "B1 new" not in txt
    assert "Voltage: 230 Volts" in txt and "SEARCH TERMS" not in txt


def test_projection_keeps_discovery_and_real_ai_live():
    before = ScoreRates(discovery=0.25, shortlist=0.125, pick=0.125, real_ai=0.5, cherry_score=0, n_agents=8,
                        discovered_n=2, shortlisted_n=1, picked_n=1, real_ai_mentions=2, real_ai_answers=4)
    ds = [RerunDecision(persona_id=f"p{i}", split="train", mode="fixed", picked_seller=i < 3, shortlisted_seller=i < 5)
          for i in range(8)]
    sr = split_rates(ds, {f"p{i}" for i in range(8)})
    after = projected(before, sr)
    assert after.projected and after.discovery == 0.25 and after.real_ai == 0.5
    assert (after.shortlisted_n, after.picked_n) == (5, 3)
    # 100*(0.15*.25 + 0.25*5/8 + 0.40*3/8 + 0.20*.5) = 44.4
    assert after.cherry_score == 44.4


def test_advice_only_for_business_and_ads_rows_behind():
    rows = [EvidenceRow(key="price", signal="Price", seller_value="₹2,199", competitor_value="median ₹1,599",
                        numbers=[2199, 1599, 600, 37.5, 37.5, 20, 5], fixable_by="business", seller_behind=True),
            EvidenceRow(key="images", signal="Images", seller_value="8", competitor_value="11", numbers=[8, 11, 6],
                        fixable_by="listing", seller_behind=True),
            EvidenceRow(key="reviews", signal="Reviews", seller_value="2,000", competitor_value="1,500", numbers=[2000, 1500],
                        fixable_by="business", seller_behind=False)]
    cards = advice_cards(rows)
    assert [c.key for c in cards] == ["price"] and "does not change your price" in cards[0].body



def test_claim_support_is_strict():
    from app.pipeline.fixer import claim_supported
    title = "ACTIVA ABS Super Chef 900 Watts Powerful Motor Mixer Grinder 4 Jars, Stainless Blade, 2 Years Warranty"
    assert claim_supported("900 Watts", "900 Watts", title)
    assert claim_supported("1300-watt heating element", "1300 Watts heating element", "Wattage: 1300 Watts heating element")
    assert not claim_supported("Heavy Duty Motor", title, title)  # 'heavy duty' is not in the source
    assert not claim_supported("4 Stainless Steel Jars", title, title)  # the source says Stainless BLADE
    assert not claim_supported("1000 Watts", "900 Watts", title)  # number must match
    assert not claim_supported("900 Watts", "950 Watts", title)  # quote must exist in the source



def test_claim_supported_by_one_field_of_own_data():
    from datetime import UTC, datetime
    from app.pipeline.fixer import seller_fields, supported_anywhere
    from app.schemas.product import Badges, ProductSnapshot
    sn = ProductSnapshot(asin="B07WMS7TWB", title="Pigeon Amaze Plus Electric Kettle 1.5 L, 1300 Watt, Stainless Steel Body",
                         bullets=["FAST BOIL: This 1300W kettle has concealed heating elements"],
                         product_information={"Wattage": "1300 Watts", "Capacity": "1.5 litres"},
                         badges=Badges(amazons_choice=False), fetched_at=datetime.now(UTC))
    f = seller_fields(sn, None)
    assert supported_anywhere("Stainless Steel Body", "wrong quote", "", f)
    assert supported_anywhere("concealed heating elements", None, "", f)
    assert supported_anywhere("1.5 litre capacity", None, "", f)
    assert not supported_anywhere("360-degree swivel base", None, "", f)
    assert not supported_anywhere("2000 Watt", None, "", f)


def test_remove_span_trims_dangling_connectors():
    assert remove_span("Electric Kettle 1.5 Litre 1300 Watt with Auto Shut-off", "Auto Shut-off") == "Electric Kettle 1.5 Litre 1300 Watt"
