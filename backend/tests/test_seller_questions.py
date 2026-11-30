"""Fix-tab seller questions: duplicates merged per attribute, typed answers saved as seller-provided facts,
empty/skipped answers ignored, numbers checked."""
import pytest
from fastapi import HTTPException

import app.api.fix as fix_api
from app.pipeline.fixer import mark_seller_provided
from app.pipeline.questions import clean_answer, merge_questions, question_id_for_spec
from app.schemas.analysis import (FixAttribute, FixChange, FixResult, ListingFix, SellerAnswer, YesNoAnswers,
                                  YesNoQuestion)
from app.core.auth import CurrentUser

# the questions saved on a real fix (audit 1913d984, 2026-11-30): warranty and batteries each asked twice
REAL = ["What is the warranty period and type for this product?",
        "How many batteries are required to operate this clock?",
        "What is your product's Warranty Type? (not found in your listing or USP)",
        "What is your product's Number of Batteries? (not found in your listing or USP)"]


def test_duplicate_questions_merge_into_one_per_attribute():
    qs = merge_questions(REAL)
    assert [(q.id, q.question, q.kind, len(q.asked_as)) for q in qs] == [
        ("q-warranty", "Warranty: period and type?", "text", 2),
        ("q-batteries", "Batteries: how many?", "number", 2)]


def test_unrelated_free_text_questions_stay_and_exact_repeats_drop():
    qs = merge_questions(["What is the manufacture year of this batch?", "What is the manufacture year of this batch?",
                          "What are the official recommended uses for this product?",
                          "What is your product's Recommended Uses For Product? Winning products state it."])
    assert [q.question for q in qs] == ["Recommended uses?", "What is the manufacture year of this batch?"]
    assert question_id_for_spec("Recommended Uses For Product") == "q-recommended-uses"


def test_answers_are_trimmed_and_numbers_checked():
    num, txt = merge_questions(REAL)[1], merge_questions(REAL)[0]
    assert clean_answer(num, " 2 ") == "2"
    assert clean_answer(num, "") is None and clean_answer(txt, "   ") is None
    with pytest.raises(ValueError):
        clean_answer(num, "two AA")
    assert clean_answer(txt, "1 year, manufacturer") == "1 year, manufacturer"


def _fix_row():
    fr = FixResult(audit_id="a", status="done", original_title="T", original_bullets=[],
                   fix=ListingFix(title="T", bullets=[], attributes=[], search_terms=[], advice=[], removed_claims=[],
                                  questions_for_seller=REAL, claims=[]),
                   yes_no=[YesNoQuestion(id="y1", claim="Silent movement", question="?")])
    return {"id": "row1", "data": fr.model_dump(mode="json")}


@pytest.fixture
def api(monkeypatch):
    saved = {}
    row = _fix_row()

    class Q:
        def update(self, data):
            saved["data"] = data["data"]
            return self

        def eq(self, *_):
            return self

        async def execute(self):
            return None

    class DB:
        def table(self, _):
            return Q()

    async def client():
        return DB()

    async def owned(*_):
        return {"id": "a", "status": "done"}

    async def latest(*_):
        return {"id": "row1", "data": saved.get("data", row["data"])}
    monkeypatch.setattr(fix_api, "get_service_client", client)
    monkeypatch.setattr(fix_api, "_owned_audit", owned)
    monkeypatch.setattr(fix_api, "_latest", latest)
    user = CurrentUser(id="u", email=None)

    async def post(**body):
        return await fix_api.answer_questions("a", YesNoAnswers(**body), user)
    return post, saved


async def test_typed_answers_become_seller_facts_and_empty_or_skipped_are_ignored(api):
    post, saved = api
    fr = await post(answers={"y1": "yes"}, values={"q-warranty": "1 year, manufacturer", "q-batteries": ""},
                    skip={"q-batteries": True})
    assert fr.seller_facts == ["Silent movement"]
    assert [(a.id, a.value) for a in fr.seller_answers] == [("q-warranty", "1 year, manufacturer")]
    oq = {q.id: q for q in fr.open_questions}
    assert oq["q-batteries"].skipped and oq["q-batteries"].answer is None
    assert saved["data"]["seller_answers"][0]["value"] == "1 year, manufacturer"
    fr = await post(values={"q-warranty": "  "})  # clearing an answer removes the fact
    assert fr.seller_answers == []


async def test_bad_number_and_unknown_ids_are_rejected(api):
    post, _ = api
    with pytest.raises(HTTPException) as e:
        await post(values={"q-batteries": "two"})
    assert e.value.status_code == 422
    with pytest.raises(HTTPException) as e:
        await post(values={"q-made-up": "x"})
    assert e.value.status_code == 422


def test_changes_using_seller_facts_are_marked_provided_by_you():
    fix = ListingFix(title="Wall clock, silent movement", bullets=[], search_terms=[], advice=[], removed_claims=[],
                     questions_for_seller=[], claims=[],
                     attributes=[FixAttribute(name="Number of Batteries", value="2", source="seller_answer")])
    ch = [FixChange(id="title", label="Title", after="Wall clock, silent movement"),
          FixChange(id="attr:Number of Batteries", label="Attribute", after="Number of Batteries: 2"),
          FixChange(id="bullet:0", label="Bullet 1", after="Easy to read dial with 2 hands")]
    out = {c.id: c.provided_by_seller for c in mark_seller_provided(
        ch, fix, ["Silent movement"], [SellerAnswer(id="q-batteries", question="Batteries: how many?", value="2")])}
    # "2" is too short to match free text, so only the attribute filled from it is marked
    assert out == {"title": True, "attr:Number of Batteries": True, "bullet:0": False}
