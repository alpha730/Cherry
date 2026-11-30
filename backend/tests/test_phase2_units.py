from datetime import UTC, datetime

from app.pipeline.mention import detect
from app.pipeline.scoring import compute_score, faithful, numbers_in, per_query
from app.schemas.agent import AgentResult, Persona
from app.schemas.analysis import RealAICheck
from app.schemas.product import Badges, ProductSnapshot


def snap(**kw):
    base = dict(asin="B0GWCRPGDB", title="Longway Super Pro Juicer Mixer Grinder 750W 4 Jars",
                main_title="Longway Super Pro Juicer Mixer Grinder", brand="LONGWAY",
                badges=Badges(amazons_choice=True), fetched_at=datetime.now(UTC))
    base.update(kw)
    return ProductSnapshot(**base)


def test_numbers_and_faithfulness():
    assert numbers_in("₹1,599 is 59.4% below ₹3,939 for 6 of 8 buyers") == [1599, 59.4, 3939, 6, 8]
    allowed = {1599.0, 3939.0, 59.4, 6.0, 8.0}
    assert faithful("Your ₹1,599 price is 59.4% below the ₹3,939 median for 6 of 8 buyers", allowed) == []
    assert faithful("Competitors have 4.5★ ratings", allowed) == [4.5]


def _res(pid, pick, discovered, top3):
    return AgentResult(persona_id=pid, discovered=discovered, top3=top3, pick_asin=pick, per_candidate_reasons={},
                       deciding_factor="x")


def test_score_matches_hand_calculation():
    S = "SELLER"
    results = {"p1": _res("p1", S, True, [S, "A"]), "p2": _res("p2", "A", True, ["A", S]),
               "p3": _res("p3", "B", False, ["B"]), "p4": _res("p4", "A", True, ["A", "B"])}
    checks = [RealAICheck(persona_id="p1", engine="ai_mode", query="q", mentioned=True, match_method="exact", answer="a"),
              RealAICheck(persona_id="p3", engine="ai_mode", query="q", mentioned=False, brand_mentioned=True,
                          match_method="none", answer="c"),
              RealAICheck(persona_id="p2", engine="ai_mode", query="q", mentioned=False, match_method="none", answer="b")]
    s = compute_score(S, results, checks)
    # brand-only answer counts in the denominator, not the numerator: R = 1/3
    # D=3/4, S=2/4, P=1/4, R=1/3 -> 100*(0.15*.75 + 0.25*.5 + 0.40*.25 + 0.20/3) = 40.4
    assert (s.discovered_n, s.shortlisted_n, s.picked_n, s.real_ai_mentions, s.real_ai_answers, s.real_ai_brand_only) == (3, 2, 1, 1, 3, 1)
    assert s.cherry_score == 40.4


def test_per_query_outcomes():
    p = [Persona(persona_id=f"p{i}", name="n", age_band="a", city_tier="t", budget_inr=1, priorities=[], deal_breakers=[],
                 expertise="e", query_style="short_keyword", query=f"q{i}", split="train") for i in (1, 2, 3, 4)]
    r = {"p1": _res("p1", "S", True, ["S"]), "p2": _res("p2", "A", True, ["A"]), "p3": _res("p3", "A", False, ["A"])}
    assert [o.outcome for o in per_query("S", p, r, {})] == ["won", "lost", "not_found", "failed"]


def test_mention_detection_product_level():
    sn = snap()  # Longway Super Pro Juicer Mixer Grinder
    cw = ["mixer", "grinder"]
    kw = dict(brand_terms=["longway"], category_words=cw)
    assert detect("See amazon.in/dp/B0GWCRPGDB", [], sn, **kw).method == "exact"
    assert detect("Try the Longway Super Pro Juicer, ₹1,599.", [], sn, **kw).method == "brand_model"
    assert detect("Longway also makes grinders.", [], sn, **kw).method == "brand_only"
    assert detect("The Super Pro Juicer is great value.", [], sn, **kw).method == "none"  # no brand -> not the product
    assert detect("Bajaj Rex and Prestige Iris are popular.", [], sn, **kw).method == "none"


def test_other_model_of_same_brand_is_brand_only():
    sn = snap(asin="B07WMS7TWB", brand="Pigeon", title="Pigeon Amaze Plus Electric Kettle 1.5 L, 1300 Watt",
              main_title="Pigeon Amaze Plus Electric Kettle")
    res = detect("Budget pick: Pigeon Kessel Multipurpose Kettle.", [], sn, brand_terms=["pigeon"],
                 category_words=["electric", "kettle"])
    assert res.method == "brand_only"


def test_generic_attribute_words_do_not_count_as_a_mention():
    sn = snap(asin="B00TE7QY7S", brand="Pigeon",
              title="Pigeon By Stovekraft Favourite Induction Base Aluminium Pressure Cooker with Outer Lid, 5 Litre",
              main_title="Pigeon Favourite Induction Base Aluminium Pressure Cooker")
    titles = ["Prestige Induction Base Aluminium Pressure Cooker 5L", "Hawkins Induction Base Pressure Cooker",
              "Butterfly Aluminium Induction Cooker", "Bajaj Induction Base Pressure Cooker 3L"]
    ans = "Popular options: induction base aluminium pressure cookers from Prestige and Hawkins, 5 L."
    res = detect(ans, [], sn, brand_terms=["pigeon"], category_words=["pressure", "cooker"], reference_titles=titles)
    assert res.method == "none"


def test_seller_behind_thresholds_and_no_weakness_verdict():
    import asyncio
    from app.pipeline.scoring import NO_WEAKNESS, build_verdict, mark_seller_behind
    from app.schemas.analysis import EvidenceRow
    rows = [
        EvidenceRow(key="price", signal="p", seller_value="", competitor_value="", numbers=[1050, 1000, 50, 5.0, 5.0, 9, 1], fixable_by="business"),
        EvidenceRow(key="rating", signal="r", seller_value="", competitor_value="", numbers=[4.0, 4.1, 0.1, 5, 2], fixable_by="business"),
        EvidenceRow(key="reviews", signal="v", seller_value="", competitor_value="", numbers=[600, 1000, 400, 5, 3], fixable_by="business"),
    ]
    mark_seller_behind(rows, seller=snap(), results={}, products={}, comp=[])
    assert [r.seller_behind for r in rows] == [False, False, False]  # 5% / 0.1 / 60% are all inside the gaps
    v = asyncio.run(build_verdict(None, rows, {}, audit_id="a", user_id="u"))  # no LLM call needed
    assert v.reasons == [] and v.summary == NO_WEAKNESS
    rows[0].numbers[3] = 5.1
    rows[1].numbers[1] = 4.2
    rows[2].numbers[0] = 499
    mark_seller_behind(rows, seller=snap(), results={}, products={}, comp=[])
    assert [r.seller_behind for r in rows] == [True, True, True]



def test_vague_quantities_and_uncited_numbers_are_rejected():
    from app.pipeline.scoring import reason_problem
    from app.schemas.analysis import EvidenceRow
    disc = EvidenceRow(key="discovery", signal="Found", seller_value="2 of 8 searches", competitor_value="",
                       numbers=[2, 8, 1, 4], agents=["p2", "p3", "p5", "p6", "p7", "p8"], fixable_by="listing",
                       unit="searches")
    bad = "Your product was only found in 2 of 8 searches while winning products appeared across all searches."
    assert "vague" in reason_problem(bad, [disc], 8)
    assert reason_problem("Your product was found in 2 of 8 buyer searches, at organic positions 1 and 4.", [disc], 8) is None
    assert reason_problem("Your product was missed by 6 of 8 buyers.", [disc], 8) is None  # agent count of the row
    assert "not in the cited" in reason_problem("Your product costs 2199 and was found in 2 of 8 searches.", [disc], 8)
    for w in ("most", "many", "always", "significantly", "never"):
        assert reason_problem(f"Your product is {w} behind in 2 of 8 searches.", [disc], 8)



def test_unit_words_must_match_cited_row():
    from app.pipeline.scoring import reason_problem, units_in
    from app.schemas.analysis import EvidenceRow
    spec = EvidenceRow(key="spec_coverage", signal="Specs", seller_value="missing 1", competitor_value="3 of 5",
                       numbers=[1, 5, 3], agents=["p1"], fixable_by="listing", unit="winners")
    assert units_in("found in 3 of 5 winning products") == {"winners"}
    assert units_in("in 2 of 8 searches by 6 buyers") == {"searches", "buyers"}
    assert "unit" in reason_problem("Your product lacks 1 spec that appears in 3 of 5 searches.", [spec], 8)
    assert reason_problem("Your product lacks 1 spec that 3 of 5 winning products list.", [spec], 8) is None
    assert reason_problem("Your product lacks 1 spec, which affected 1 of 8 buyers.", [spec], 8) is None


def test_spec_counts_only_when_half_the_winners_state_it():
    from app.pipeline.scoring import build_evidence
    from app.schemas.agent import AgentResult
    seller = snap(asin="S000000001", product_information={"Wattage": "750 Watts"})
    winners = {f"W{i:09d}": snap(asin=f"W{i:09d}", product_information={"Wattage": "1", "Voltage": "230V"} if i < 2
                                  else {"Wattage": "1", "Capacity": "1L"} if i == 2 else {"Wattage": "1"}) for i in range(4)}
    results = {f"p{i}": AgentResult(persona_id=f"p{i}", discovered=True, top3=[a], pick_asin=a, per_candidate_reasons={},
                                    deciding_factor="x") for i, a in enumerate(winners)}
    rows = build_evidence(seller=seller, category_words=["mixer"], personas=[], results=results, search_flags={},
                          products={**winners, seller.asin: seller}, inspected={}, market=None)
    spec = next(r for r in rows if r.key == "spec_coverage")
    assert "Voltage" in spec.seller_value and "Capacity" not in spec.seller_value  # 2 of 4 = half; 1 of 4 is not
    assert spec.unit == "winners"
