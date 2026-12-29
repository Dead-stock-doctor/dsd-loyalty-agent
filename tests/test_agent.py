import json
from pathlib import Path

import httpx
import pytest
import respx

from app import agent
from app.agent import OfferDraft
from dsd_contracts import AgentTask, Lesson

TASK = AgentTask.model_validate(json.loads((Path(__file__).parent / "fixtures" / "task_milk.json").read_text()))
# MILK-1L: list 60, shelf 60, floor 38, max_cut 0.5, step 0.05, 40 units, dairy.


def task(**batch) -> AgentTask:
    return TASK.model_copy(update={"batch": TASK.batch.model_copy(update=batch)})


def lesson(lid: str) -> Lesson:
    return Lesson(lesson_id=lid, situation="dairy | 6-12h to expiry | clear | event=none | payday=no",
                  advice="When milk nears expiry, target families", alpha=3, beta=1, status="active")


def fake_llm(monkeypatch, draft: OfferDraft | Exception):
    async def draft_offer(_task):
        if isinstance(draft, Exception):
            raise draft
        return draft
    monkeypatch.setattr(agent, "draft_offer", draft_offer)


@pytest.mark.parametrize(("discount", "price", "d"), [
    (0.27, 45.0, 0.25),      # snapped to the 0.05 step
    (0.9, 38.0, 0.3667),     # max_cut 0.5 would be 30, below the floor 38
    (0.0, 57.0, 0.05),       # an offer is at least one step off
])
def test_offer_price_respects_step_max_cut_and_floor(discount, price, d):
    assert agent.offer_price(TASK, discount) == (price, d)


def test_offer_must_beat_the_shelf_price():
    assert agent.offer_price(task(price=45.0), 0.25) is None


async def test_llm_offer_is_priced_by_code_and_cites_only_used_lessons(monkeypatch):
    fake_llm(monkeypatch, OfferDraft(segment="fitness", discount=0.2, message="Protein top-up: 20% off milk",
                                     rationale="gym crowd", lessons_used=["L1", "nonsense"]))
    t = TASK.model_copy(update={"lessons": [lesson("L1"), lesson("L2")]})
    p = await agent.propose(t)
    assert (p.agent, p.action, p.price, p.discount, p.items) == ("loyalty", "offer", 48.0, 0.2, ["MILK-1L"])
    assert p.expected_recovery == 48.0 * 9 + 60.0 * 31 * 0.5   # 9 redeem; 31 left at Rs 60, half sell
    assert p.lesson_ids == ["L1"] and p.rationale.startswith("[fitness] Protein") and p.confidence == 0.5


@pytest.mark.parametrize("segment", ["nobody", "students"])   # unknown, or does not buy dairy
async def test_draft_with_a_wrong_segment_is_dropped(monkeypatch, segment):
    fake_llm(monkeypatch, OfferDraft(segment=segment, discount=0.2, message="m", rationale="r", lessons_used=[]))
    assert await agent.propose(TASK) is None


async def test_model_failure_falls_back_to_the_best_segment(monkeypatch):
    fake_llm(monkeypatch, TimeoutError())
    p = await agent.propose(TASK)
    assert p.rationale.startswith("[young_families]") and p.price == 45.0 and p.confidence == 0.3
    assert p.expected_recovery == round(45.0 * 14.4 + 60.0 * 25.6 * 0.5, 2) and p.lesson_ids == []


async def test_nothing_to_offer_when_the_floor_is_the_shelf_price(monkeypatch):
    fake_llm(monkeypatch, AssertionError("must not call the model"))
    assert await agent.propose(task(price=38.0)) is None
    assert await agent.propose(task(units=0)) is None


@respx.mock
async def test_segments_come_from_the_simulator(monkeypatch):
    from app import segments
    monkeypatch.setattr(segments, "SEGMENTS", dict(segments._FIXED))
    respx.get("http://127.0.0.1:9/loyalty/segments").mock(return_value=httpx.Response(200, json={
        "gym_regulars": {"size": 50, "response_rate": 0.2, "affinity": ["dairy"]}}))
    assert await segments.refresh() is True
    assert [s.name for s in segments.for_category("dairy")] == ["gym_regulars"]


@respx.mock
async def test_fixed_segments_stay_when_the_simulator_is_down(monkeypatch):
    from app import segments
    monkeypatch.setattr(segments, "SEGMENTS", dict(segments._FIXED))
    respx.get("http://127.0.0.1:9/loyalty/segments").mock(return_value=httpx.Response(503))
    assert await segments.refresh() is False and "fitness" in segments.SEGMENTS


def test_sell_through_comes_from_the_bandit_posterior():
    from dsd_contracts import Beta
    t = TASK.model_copy(update={"posteriors": {"dairy:6-12:0": Beta(alpha=9, beta=1)}})   # 10 h left, shelf at list
    assert agent.shelf_sell_through(t) == 0.9
    assert agent.shelf_sell_through(TASK) == 0.5                                           # unseen: Beta(1, 1)
    assert agent.expected_recovery(t, 48.0, 9) == round(48.0 * 9 + 60.0 * 31 * 0.9, 2)


async def test_learnt_shelf_rate_replaces_the_proxy(monkeypatch):
    async def rate(_task):
        return 0.8
    monkeypatch.setattr(agent, "shelf_rate", rate)
    fake_llm(monkeypatch, OfferDraft(segment="fitness", discount=0.2, message="m", rationale="r", lessons_used=[]))
    p = await agent.propose(TASK)
    assert p.expected_recovery == round(48.0 * 9 + 60.0 * 31 * 0.8, 2)


async def test_a_retired_lesson_is_never_shown_or_cited(monkeypatch):
    fake_llm(monkeypatch, OfferDraft(segment="fitness", discount=0.2, message="m", rationale="r",
                                     lessons_used=["L1", "R1"]))
    t = TASK.model_copy(update={"lessons": [lesson("L1"), lesson("R1").model_copy(update={"status": "retired"})]})
    assert "R1" not in agent.build_prompt(t) and "L1" in agent.build_prompt(t)
    assert (await agent.propose(t)).lesson_ids == ["L1"]
