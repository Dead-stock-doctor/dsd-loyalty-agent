"""Loyalty-app shopper segments, from the simulator's GET /loyalty/segments (D46). The fixed table is the fallback
when it cannot be reached. `size` is members reachable today, `response_rate` the share who redeem."""
import logging
from dataclasses import dataclass

import httpx

from .settings import settings

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Segment:
    name: str
    size: int
    response_rate: float
    affinity: tuple[str, ...]


SEGMENTS: dict[str, Segment] = {s.name: s for s in [
    Segment("young_families", 120, 0.12, ("dairy", "bakery", "produce")),
    Segment("students", 90, 0.18, ("bakery", "ready_meals", "pantry")),
    Segment("fitness", 60, 0.15, ("dairy", "produce")),
    Segment("office_lunch", 80, 0.10, ("ready_meals", "bakery")),
    Segment("seniors", 70, 0.08, ("dairy", "produce", "pantry")),
]}


_FIXED = dict(SEGMENTS)


async def refresh() -> bool:
    """Load the simulator's segments into SEGMENTS; keep the fixed ones if it does not answer properly."""
    try:
        async with httpx.AsyncClient(base_url=settings.simulator_url, timeout=5) as c:
            r = await c.get("/loyalty/segments")
            r.raise_for_status()
            loaded = {k: Segment(k, int(v["size"]), float(v["response_rate"]), tuple(v["affinity"]))
                      for k, v in r.json().items()}
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
        log.warning(f"segments from the simulator unavailable ({type(e).__name__}); using the fixed ones")
        return False
    if loaded:
        SEGMENTS.clear()
        SEGMENTS.update(loaded)
    return bool(loaded)


def for_category(category: str) -> list[Segment]:
    return [s for s in SEGMENTS.values() if category in s.affinity] or list(SEGMENTS.values())
