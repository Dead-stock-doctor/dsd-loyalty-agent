"""Loyalty-app shopper segments. The simulator has no loyalty members yet, so these are fixed here; swap in
the simulator's data when A exposes it. `size` is members reachable today, `response_rate` the share who redeem."""
from dataclasses import dataclass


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


def for_category(category: str) -> list[Segment]:
    return [s for s in SEGMENTS.values() if category in s.affinity] or list(SEGMENTS.values())
