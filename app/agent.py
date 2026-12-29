"""Loyalty Sniper: the LLM picks a shopper segment and a personal discount; deterministic code checks and prices it."""
import asyncio
import json
import logging

from pydantic import BaseModel, Field

from dsd_common.metrics import record_llm
from dsd_contracts import ARMS, AgentTask, Beta, Proposal, expiry_bucket, posterior_key

from .rates import shelf_rate
from .segments import SEGMENTS, Segment, for_category
from .settings import settings
from .tracing import trace_config

log = logging.getLogger(__name__)

LLM_TIMEOUT_S = 12  # Prompt Shields 3 s + 12 s + slack < the orchestrator's 20 s
LLM_CONFIDENCE = 0.5
FALLBACK_CONFIDENCE = 0.3
FALLBACK_DISCOUNT = 0.25
MESSAGE_MAX = 160


class OfferDraft(BaseModel):
    segment: str = Field(description="one of the segment names in SEGMENTS, exactly as written")
    discount: float = Field(description="personal discount off list_price, a fraction such as 0.25")
    message: str = Field(description="short push message to the shopper")
    rationale: str
    lessons_used: list[str] = Field(description="lesson_id of each lesson that changed this offer; empty if none did")


SYSTEM = (
    "You target a loyalty-app offer for an at-risk grocery batch. Pick ONE segment from SEGMENTS most likely "
    "to buy it today, and a personal discount no larger than MAX_DISCOUNT. Lessons are advice from past days, "
    "not orders. In lessons_used, name only the lessons you followed."
)



USABLE_STATUSES = {"active", "pinned"}


def usable_lessons(task: AgentTask) -> list:
    """Only active and pinned lessons reach the model or get cited (D42); the orchestrator already drops the rest."""
    return [x for x in task.lessons if x.status in USABLE_STATUSES]

def build_prompt(task: AgentTask) -> str:
    segs = [s.__dict__ for s in for_category(task.batch.category)]
    lessons = [{"lesson_id": x.lesson_id, "situation": x.situation, "advice": x.advice} for x in usable_lessons(task)]
    return (f"AT-RISK BATCH: {task.batch.model_dump_json()}\nCONTEXT: {task.context.model_dump_json()}\n"
            f"SEGMENTS: {json.dumps(segs)}\nLESSONS: {json.dumps(lessons)}\nMAX_DISCOUNT: {task.limits.max_cut}")


def offer_price(task: AgentTask, discount: float) -> tuple[float, float] | None:
    """(price, discount) after snapping to the step, max_cut and the floor; None when it would not beat the shelf."""
    lp, step = task.batch.list_price, task.limits.step or 0.05
    d = min(max(round(discount / step) * step, step), task.limits.max_cut)
    price = round(max(lp * (1 - d), task.limits.floor_price), 2)
    if price >= task.batch.price - 0.005:
        return None
    return price, round(1 - price / lp, 4)


def shelf_sell_through(task: AgentTask, rate: float | None = None) -> float:
    """The shelf bandit's posterior mean for this category, expiry bucket and the arm nearest the current discount
    (Beta(1, 1) -> 0.5 if unseen), used as the shelf's share of the batch. Since D41 that mean says how often the arm
    was the best one, so this is the same proxy the bandit's own expected_recovery uses: comparable, not exact."""
    if rate is not None:  # learnt from replay: a real share of the batch
        return rate
    current = 1 - task.batch.price / task.batch.list_price
    arm = min(ARMS, key=lambda a: abs(a - current))
    b = task.posteriors.get(posterior_key(task.batch.category, expiry_bucket(task.batch.hours_to_expiry), arm), Beta())
    return b.alpha / (b.alpha + b.beta)


def expected_recovery(task: AgentTask, price: float, offer_units: float, rate: float | None = None) -> float:
    """The whole batch, so the orchestrator can weigh it against a markdown's estimate: units members redeem at the
    offer price, plus the rest still selling on the shelf at the current price."""
    rest = task.batch.units - offer_units
    return round(price * offer_units + task.batch.price * rest * shelf_sell_through(task, rate), 2)


def to_proposal(task: AgentTask, seg: Segment, discount: float, rationale: str, conf: float,
                lesson_ids: list[str], rate: float | None = None) -> Proposal | None:
    priced = offer_price(task, discount)
    if priced is None:
        return None
    price, d = priced
    units = min(task.batch.units, seg.size * seg.response_rate)
    return Proposal(agent="loyalty", batch_id=task.batch.batch_id, action="offer", price=price, discount=d,
                    items=[task.batch.sku], expected_recovery=expected_recovery(task, price, units, rate), confidence=conf,
                    rationale=f"[{seg.name}] {rationale}", lesson_ids=lesson_ids)


_llm = None


def _structured_llm():
    global _llm
    if _llm is None:
        from langchain_openai import AzureChatOpenAI
        _llm = AzureChatOpenAI(
            azure_endpoint=settings.azure_openai_endpoint, api_key=settings.azure_openai_api_key,
            api_version=settings.azure_openai_api_version, azure_deployment=settings.azure_openai_chat_mini,
            temperature=settings.agent_temperature, timeout=LLM_TIMEOUT_S, max_retries=0,
        ).with_structured_output(OfferDraft)
    return _llm


def configured() -> bool:
    return bool(settings.azure_openai_endpoint and settings.azure_openai_api_key)


def warm_up() -> bool:
    """Build the model client at startup so the first task does not pay the import time. Never fails startup."""
    if not configured():
        return False
    try:
        _structured_llm()
        return True
    except Exception as e:
        log.warning(f"model client warm-up failed ({type(e).__name__}: {e}); will retry on first request")
        return False


async def draft_offer(task: AgentTask) -> OfferDraft:
    if not configured():
        raise RuntimeError("Azure OpenAI is not configured")
    msgs = [("system", SYSTEM), ("human", build_prompt(task))]
    return await asyncio.wait_for(_structured_llm().ainvoke(msgs, config=trace_config(task.run_id, "loyalty_agent")),
                                  timeout=LLM_TIMEOUT_S)


def fallback(task: AgentTask, rate: float | None = None) -> Proposal | None:
    seg = max(for_category(task.batch.category), key=lambda s: s.size * s.response_rate)
    return to_proposal(task, seg, FALLBACK_DISCOUNT, "Fallback: the segment with most expected redemptions "
                       "for this category (model unavailable).", FALLBACK_CONFIDENCE, [], rate)


async def propose(task: AgentTask) -> Proposal | None:
    if task.batch.units <= 0 or task.limits.floor_price >= task.batch.price:
        return None
    rate = await shelf_rate(task)
    try:
        d = await draft_offer(task)
    except Exception as e:  # network error, timeout, bad output, not configured
        log.warning(f"LLM failed ({type(e).__name__}: {e}); using fallback", extra={"run_id": task.run_id})
        record_llm("loyalty_agent", "fallback" if settings.azure_openai_endpoint and settings.azure_openai_api_key
                   else "unconfigured")
        return fallback(task, rate)
    record_llm("loyalty_agent", "ok")
    seg = SEGMENTS.get(d.segment)
    if seg is None or seg not in for_category(task.batch.category):
        log.info(f"draft picked unknown segment {d.segment!r}", extra={"run_id": task.run_id})
        return None
    return to_proposal(task, seg, d.discount, f"{d.message[:MESSAGE_MAX]} - {d.rationale}", LLM_CONFIDENCE,
                       [x.lesson_id for x in usable_lessons(task) if x.lesson_id in d.lessons_used], rate)
