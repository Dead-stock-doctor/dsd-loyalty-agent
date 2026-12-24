"""The shelf's sell-through rate for a batch at its current price: learning keeps it in memory as
"st:<posterior key>" (share of a batch that sells at that arm, by replay). Optional: None on any failure."""
import logging

import httpx

from dsd_contracts import ARMS, AgentTask, expiry_bucket, posterior_key

from .settings import settings

log = logging.getLogger(__name__)
TIMEOUT_S = 1.0


async def shelf_rate(task: AgentTask) -> float | None:
    if not settings.memory_url:  # turned off (unit tests)
        return None
    current = 1 - task.batch.price / task.batch.list_price
    arm = min(ARMS, key=lambda a: abs(a - current))
    key = "st:" + posterior_key(task.batch.category, expiry_bucket(task.batch.hours_to_expiry), arm)
    try:
        async with httpx.AsyncClient(base_url=settings.memory_url, timeout=TIMEOUT_S) as c:
            r = await c.get("/posteriors", params=[("keys", key)])
            r.raise_for_status()
            b = r.json().get(key)
            return None if b is None else b["alpha"] / (b["alpha"] + b["beta"])
    except (httpx.HTTPError, ValueError, KeyError, TypeError, ZeroDivisionError) as e:
        log.info(f"sell-through rate unavailable ({type(e).__name__}); using the posterior mean")
        return None
