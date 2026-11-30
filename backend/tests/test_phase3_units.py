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



def test_majority_of_three_votes():
    from app.pipeline.fixer import majority
    S = "SELLER0001"
    v = lambda pick, top3: RerunDecision(persona_id="p1", split="train", mode="fixed", pick_asin=pick, top3=top3)  # noqa: E731
    assert majority([v(S, [S, "A"]), v(S, [S]), v("A", ["A", S])], S)[:3] == (True, True, S)
    assert majority([v("A", ["A", S]), v(S, [S]), v("B", ["B"])], S)[:2] == (False, True)  # 1 of 3 picks, 2 of 3 shortlists
    assert majority([v("A", ["A"]), v("B", ["B"]), v("C", ["C"])], S)[2] is None  # no majority pick


def test_search_match_coverage():
    from app.pipeline.fixer import search_match
    cov, words, missing = search_match("mixer grinder 750 watt 3 jars under 2000", "Mixer Grinder 750W with 3 Jars", [], ["longway"])
    assert words == ["mixer", "grinder", "watt", "jars"] and missing == ["watt"] and cov == 0.75


def test_headline_fixed_vs_control():
    from app.pipeline.fixer import headline
    f = [RerunDecision(persona_id=f"p{i}", split="held_out" if i < 2 else "train", mode="fixed", picked_seller=i in (0, 2, 3),
                       shortlisted_seller=True) for i in range(8)]
    c = [RerunDecision(persona_id=f"p{i}", split="held_out" if i < 2 else "train", mode="control", picked_seller=i == 2,
                       shortlisted_seller=i < 4) for i in range(8)]
    h = headline(f, c, {"p0", "p1"}, 3)
    assert (h.held_out_fixed_picks, h.held_out_control_picks, h.all_fixed_picks, h.all_control_picks) == (1, 0, 3, 1)
    assert h.verdict == "fix_better"


def test_removed_claim_becomes_yes_no_question():
    from app.pipeline.fixer import banned_hits, yes_no_question
    q = yes_no_question("360-degree swivel base")
    assert "360-degree swivel base" in q and "yes / no" in q
    assert banned_hits("Minimize operational risks with the motor", [], "") == ["risks"]
    assert banned_hits("2 year guaranteed protection, hazard free", [], "") == ["guaranteed", "protection", "hazard"]
    assert banned_hits("Comes with a Safety Lock", [], "Special Features: Safety Lock") == []



def test_missed_search_key_terms_drop_filler():
    from app.pipeline.fixer import key_terms, matched_terms
    terms = key_terms("I need the best induction pressure cooker under 2000", ["pigeon"])
    assert terms == ["induction", "pressure", "cooker"]
    assert matched_terms(terms, "Aluminium Pressure Cooker 5 Litres, induction base cookers") == ["induction", "pressure", "cooker"]



def test_key_terms_filler_numbers_and_banned_words():
    from app.pipeline.fixer import key_terms
    assert key_terms("Find me a juicer mixer grinder for home", []) == ["juicer", "mixer", "grinder"]
    assert key_terms("I need a kitchen mixer with four jars", []) == ["mixer", "4", "jars"]
    assert key_terms("best induction pressure cooker under two thousand", []) == ["induction", "pressure", "cooker"]
    assert key_terms("Show me a safe induction pressure cooker", []) == ["induction", "pressure", "cooker"]
    assert key_terms("5 litre cooker under 2000", []) == ["5", "litre", "cooker"]


def test_contact_and_importer_keys_are_not_specs():
    from app.pipeline.scoring import is_spec_key
    assert not is_spec_key("Importer Contact Information") and not is_spec_key("Packer Contact Information")
    assert is_spec_key("Recommended Uses For Product") and is_spec_key("Wattage")


def test_orphaned_audit_detection():
    from app.pipeline import events
    from app.pipeline.recover import is_orphaned
    assert is_orphaned({"id": "x-orphan", "status": "running"})
    events.channel("x-live")
    try:
        assert not is_orphaned({"id": "x-live", "status": "running"})
        assert not is_orphaned({"id": "x-orphan", "status": "done"})
    finally:
        events.CHANNELS.pop("x-live", None)
