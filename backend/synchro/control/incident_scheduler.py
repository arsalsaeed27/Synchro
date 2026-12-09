"""Seeded automatic incidents: the same seed always produces the same schedule.

A pure function of (main road, seed, duration), so the fixed-timer run and the adaptive run of a
scenario meet exactly the same disruption and stay comparable.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from synchro.domain.enums import IncidentType

# Simulation seconds.
FIRST_AT_RANGE: Final = (60, 180)
MIN_GAP_SEC: Final = 180  # between the starts of two incidents
DEFAULT_PER_HOUR: Final = 7
MAX_ACTIVE: Final = 2  # of the incidents that block traffic
MIN_LEFT_SEC: Final = 30  # nothing starts this close to the end of the run
# these narrow the road and count towards MAX_ACTIVE
FLOW_KINDS: Final = (IncidentType.ROAD_WORKS, IncidentType.ACCIDENT, IncidentType.BREAKDOWN)
DURATION_RANGE: Final = {
    IncidentType.ROAD_WORKS: (600, 600),
    IncidentType.BREAKDOWN: (120, 240),
    IncidentType.ACCIDENT: (180, 300),
    IncidentType.DEMAND_SURGE: (180, 300),
    IncidentType.EMERGENCY_VEHICLE: (120, 180),
}
MIN_WRECK_EDGE_M: Final = 25.0
MIN_WORKS_EDGE_M: Final = 60.0


@dataclass(frozen=True, slots=True)
class MainEdge:
    """A main-road edge an incident may strike."""

    edge: str
    car_lanes: tuple[int, ...]
    length: float


@dataclass(frozen=True, slots=True)
class PlannedIncident:
    """One entry of the schedule."""

    type: IncidentType
    target_edge_id: str
    start_at_sec: int
    duration_sec: int
    severity: float | None = None
    lane_index: int | None = None


def gap_range(per_hour: int) -> tuple[int, int]:
    """Shortest and longest time between two starts: the mean +-20 %, never under MIN_GAP_SEC."""
    mean = 3600 / per_hour
    low = max(MIN_GAP_SEC, round(mean * 0.8))
    return low, max(low, round(mean * 1.2))


def plan_incidents(
    main_road: Sequence[MainEdge],
    seed: int,
    duration_sec: int,
    per_hour: int = DEFAULT_PER_HOUR,
) -> tuple[PlannedIncident, ...]:
    """The schedule of one run: spaced-out incidents at random times.

    Starts are at least ``MIN_GAP_SEC`` apart, at most ``MAX_ACTIVE`` traffic-blocking incidents
    run at once, and two never share a road. Weather is not an incident.
    """
    roads = sorted(main_road, key=lambda e: e.edge)
    # a lane to be blocked needs a second lane beside it
    wide = [e for e in roads if len(e.car_lanes) >= 2 and e.length >= MIN_WRECK_EDGE_M]
    long = [e for e in wide if e.length >= MIN_WORKS_EDGE_M]
    if not roads:
        return ()
    rng = random.Random(f"{seed}/incidents")
    gaps = gap_range(per_hour)
    kinds = [
        k
        for k in DURATION_RANGE
        if not (k is IncidentType.ROAD_WORKS and not long)
        and not (k in (IncidentType.ACCIDENT, IncidentType.BREAKDOWN) and not wide)
    ]
    deck: list[IncidentType] = []
    schedule: list[PlannedIncident] = []
    t = rng.randint(*FIRST_AT_RANGE)
    while t < duration_sec - MIN_LEFT_SEC:
        active = [p for p in schedule if p.start_at_sec + p.duration_sec > t]
        full = sum(p.type in FLOW_KINDS for p in active) >= MAX_ACTIVE
        busy = {p.target_edge_id for p in active}
        if not deck:
            deck = rng.sample(kinds, len(kinds))

        def places(kind: IncidentType, busy: set[str] = busy) -> list[MainEdge]:
            if kind is IncidentType.ROAD_WORKS:
                pool = long
            else:
                pool = wide if kind in FLOW_KINDS else roads
            return [e for e in pool if e.edge not in busy]

        usable = [k for k in deck if places(k) and not (full and k in FLOW_KINDS)]
        if not usable:  # only blocking kinds left and no room: take any other kind
            usable = [k for k in kinds if places(k) and not (full and k in FLOW_KINDS)]
        if usable:
            kind = usable[0]
            if kind in deck:
                deck.remove(kind)
            road = rng.choice(places(kind))
            duration = min(rng.randint(*DURATION_RANGE[kind]), duration_sec - t)
            severity, lane = None, None
            if kind in FLOW_KINDS:
                lane = rng.choice(road.car_lanes)
            if kind is IncidentType.ACCIDENT:
                severity = float(rng.choice((2, 3)))
            schedule.append(PlannedIncident(kind, road.edge, t, duration, severity, lane))
        t += rng.randint(*gaps)
    return tuple(schedule)
