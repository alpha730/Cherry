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
              RealAICheck(persona_id="p2", engine="ai_mode", query="q", mentioned=False, match_method="none", answer="b")]
    s = compute_score(S, results, checks)
    # D=3/4, S=2/4, P=1/4, R=1/2 -> 100*(0.15*.75 + 0.25*.5 + 0.40*.25 + 0.20*.5) = 43.75
    assert (s.discovered_n, s.shortlisted_n, s.picked_n, s.real_ai_mentions, s.real_ai_answers) == (3, 2, 1, 1, 2)
    assert s.cherry_score == 43.8 or s.cherry_score == 43.7  # round-half-even safe


def test_per_query_outcomes():
    p = [Persona(persona_id=f"p{i}", name="n", age_band="a", city_tier="t", budget_inr=1, priorities=[], deal_breakers=[],
                 expertise="e", query_style="short_keyword", query=f"q{i}", split="train") for i in (1, 2, 3, 4)]
    r = {"p1": _res("p1", "S", True, ["S"]), "p2": _res("p2", "A", True, ["A"]), "p3": _res("p3", "A", False, ["A"])}
    assert [o.outcome for o in per_query("S", p, r, {})] == ["won", "lost", "not_found", "failed"]


def test_mention_detection_exact_fuzzy_none():
    sn = snap()
    cw = ["mixer", "grinder"]
    assert detect("Try the Longway Super Pro, ₹1,599.", [], sn, brand_terms=["longway"], category_words=cw).method == "exact"
    assert detect("See amazon.in/dp/B0GWCRPGDB", [], sn, brand_terms=[], category_words=cw).method == "exact"
    assert detect("The Super Pro Juicer is great value.", [], sn, brand_terms=["longway"], category_words=cw).method == "fuzzy"
    assert detect("Bajaj Rex and Prestige Iris are popular.", [], sn, brand_terms=["longway"], category_words=cw).method == "none"


def test_generic_attribute_words_do_not_count_as_a_mention():
    sn = snap(asin="B00TE7QY7S", brand="Pigeon",
              title="Pigeon By Stovekraft Favourite Induction Base Aluminium Pressure Cooker with Outer Lid, 5 Litre",
              main_title="Pigeon Favourite Induction Base Aluminium Pressure Cooker")
    titles = ["Prestige Induction Base Aluminium Pressure Cooker 5L", "Hawkins Induction Base Pressure Cooker",
              "Butterfly Aluminium Induction Cooker", "Bajaj Induction Base Pressure Cooker 3L"]
    ans = "Popular options: induction base aluminium pressure cookers from Prestige and Hawkins, 5 L."
    res = detect(ans, [], sn, brand_terms=["pigeon"], category_words=["pressure", "cooker"], reference_titles=titles)
    assert res.method == "none"
