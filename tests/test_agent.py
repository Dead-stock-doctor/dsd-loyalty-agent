import json
from pathlib import Path

import pytest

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
    assert p.expected_recovery == 48.0 * 9      # 60 members x 0.15 redeem
    assert p.lesson_ids == ["L1"] and p.rationale.startswith("[fitness] Protein") and p.confidence == 0.5


@pytest.mark.parametrize("segment", ["nobody", "students"])   # unknown, or does not buy dairy
async def test_draft_with_a_wrong_segment_is_dropped(monkeypatch, segment):
    fake_llm(monkeypatch, OfferDraft(segment=segment, discount=0.2, message="m", rationale="r", lessons_used=[]))
    assert await agent.propose(TASK) is None


async def test_model_failure_falls_back_to_the_best_segment(monkeypatch):
    fake_llm(monkeypatch, TimeoutError())
    p = await agent.propose(TASK)
    assert p.rationale.startswith("[young_families]") and p.price == 45.0 and p.confidence == 0.3
    assert p.expected_recovery == round(45.0 * 120 * 0.12, 2) and p.lesson_ids == []


async def test_nothing_to_offer_when_the_floor_is_the_shelf_price(monkeypatch):
    fake_llm(monkeypatch, AssertionError("must not call the model"))
    assert await agent.propose(task(price=38.0)) is None
    assert await agent.propose(task(units=0)) is None
