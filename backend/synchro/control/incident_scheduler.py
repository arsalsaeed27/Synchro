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

# Simulation seconds. A short demonstration at 3x speed shows about 600 to 700 of them.
FIRST_AT_SEC: Final = 45
DEFAULT_PER_HOUR: Final = 55  # a start every 40 to 90 s
MAX_ACTIVE: Final = 3
MIN_LEFT_SEC: Final = 30  # nothing starts this close to the end of the run
DURATION_RANGE: Final = {
    IncidentType.BREAKDOWN: (60, 150),
    IncidentType.ACCIDENT: (60, 150),
    IncidentType.ROAD_BLOCKAGE: (30, 60),  # a closed corridor jams the whole town quickly
    IncidentType.DEMAND_SURGE: (90, 150),
    IncidentType.EMERGENCY_VEHICLE: (120, 180),
    IncidentType.RAIN: (60, 150),
}
ONE_AT_A_TIME: Final = (IncidentType.ROAD_BLOCKAGE, IncidentType.RAIN)
MIN_WRECK_EDGE_M: Final = 25.0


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
    """Shortest and longest time between two starts for ``per_hour`` incidents an hour.

    The gap varies from 8/13 to 18/13 of the mean (40 to 90 s at the default rate).
    """
    mean = 3600 / per_hour
    return max(1, round(mean * 8 / 13)), max(1, int(mean * 18 / 13))


def plan_incidents(
    main_road: Sequence[MainEdge],
    seed: int,
    duration_sec: int,
    rain: bool = True,
    per_hour: int = DEFAULT_PER_HOUR,
) -> tuple[PlannedIncident, ...]:
    """The schedule of one run: frequent, overlapping incidents at random times.

    Never more than ``MAX_ACTIVE`` at once, never two on one road, and every kind appears before
    any repeats. ``rain=False`` leaves out showers (the whole run is already wet).
    """
    roads = sorted(main_road, key=lambda e: e.edge)
    # a wreck needs room for the queue to be seen and a second lane to get past it
    wide = [e for e in roads if len(e.car_lanes) >= 2 and e.length >= MIN_WRECK_EDGE_M]
    if not roads:
        return ()
    rng = random.Random(f"{seed}/incidents")
    gaps = gap_range(per_hour)
    kinds = [k for k in DURATION_RANGE if rain or k is not IncidentType.RAIN]
    if not wide:
        kinds = [k for k in kinds if k not in (IncidentType.BREAKDOWN, IncidentType.ACCIDENT)]
    deck: list[IncidentType] = []
    schedule: list[PlannedIncident] = []
    t = FIRST_AT_SEC
    while t < duration_sec - MIN_LEFT_SEC:
        active = [p for p in schedule if p.start_at_sec + p.duration_sec > t]
        if len(active) >= MAX_ACTIVE:
            t = min(p.start_at_sec + p.duration_sec for p in active)
            continue
        if not deck:
            deck = rng.sample(kinds, len(kinds))
        busy_kinds = {p.type for p in active if p.type in ONE_AT_A_TIME}
        busy_roads = {p.target_edge_id for p in active if p.type is not IncidentType.RAIN}
        for kind in deck:
            lane_kind = kind in (IncidentType.BREAKDOWN, IncidentType.ACCIDENT)
            free = [e for e in (wide if lane_kind else roads) if e.edge not in busy_roads]
            if kind not in busy_kinds and (free or kind is IncidentType.RAIN):
                break
        else:
            t += gaps[0]
            continue
        deck.remove(kind)
        low, high = DURATION_RANGE[kind]
        duration = min(rng.randint(low, high), duration_sec - t)
        road = rng.choice(free or roads)
        severity, lane = None, None
        if lane_kind:
            lane = rng.choice(road.car_lanes)
            if kind is IncidentType.ACCIDENT:
                severity = float(rng.choice((2, 3)))
        schedule.append(PlannedIncident(kind, road.edge, t, duration, severity, lane))
        t += rng.randint(*gaps)
    return tuple(schedule)


# local weather has its own random stream, so adding it left the incident schedule unchanged
WEATHER_FIRST_AT_SEC: Final = 60
WEATHER_LASTS: Final = (60, 120)
WEATHER_PAUSE: Final = (30, 90)  # dry time between two events
WEATHER_RADIUS_M: Final = (60, 100)


def plan_weather(
    main_road: Sequence[MainEdge], seed: int, duration_sec: int, rain: bool = True
) -> tuple[PlannedIncident, ...]:
    """Seeded local rain and smog, one at a time; ``severity`` is the radius in metres."""
    roads = sorted(main_road, key=lambda e: e.edge)
    if not roads:
        return ()
    rng = random.Random(f"{seed}/weather")
    kinds = [IncidentType.LOCAL_RAIN, IncidentType.SMOG] if rain else [IncidentType.SMOG]
    turn = rng.randrange(len(kinds))
    events: list[PlannedIncident] = []
    t = WEATHER_FIRST_AT_SEC
    while t < duration_sec - MIN_LEFT_SEC:
        duration = min(rng.randint(*WEATHER_LASTS), duration_sec - t)
        radius = float(rng.randint(*WEATHER_RADIUS_M))
        kind = kinds[(turn + len(events)) % len(kinds)]
        events.append(PlannedIncident(kind, rng.choice(roads).edge, t, duration, radius))
        t += duration + rng.randint(*WEATHER_PAUSE)
    return tuple(events)
