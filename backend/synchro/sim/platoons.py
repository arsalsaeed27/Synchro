"""Platoon detection (SIMULATION.md §5): a group of moving vehicles about to reach a stop line."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Final

from synchro.domain.value_objects import Platoon

PLATOON_MIN_VEHICLES: Final = 4
PLATOON_SPAN_M: Final = 60.0  # the group's front and rear are at most this far apart
PLATOON_HORIZON_SEC: Final = 10.0  # only platoons arriving within this time count
MOVING_SPEED: Final = 4.0  # m/s; slower vehicles are a queue, not an arriving platoon


def detect_platoon(vehicles: Iterable[tuple[float, float]]) -> Platoon | None:
    """The first platoon that will arrive within the horizon.

    ``vehicles`` are ``(metres to the stop line, speed m/s)`` pairs of the vehicles on a link.
    Returns None if no 4 moving vehicles within 60 m of each other will arrive within 10 s.
    """
    moving = sorted((d, v) for d, v in vehicles if v >= MOVING_SPEED)
    for i, (front_distance, front_speed) in enumerate(moving):
        eta = front_distance / front_speed
        if eta > PLATOON_HORIZON_SEC:
            continue
        size = sum(1 for d, _ in moving[i:] if d - front_distance <= PLATOON_SPAN_M)
        if size >= PLATOON_MIN_VEHICLES:
            return Platoon(size, round(eta, 1))
    return None
