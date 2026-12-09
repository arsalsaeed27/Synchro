"""Automatic schedule, stalled vehicles, rain and the before/during/after measurement."""

from __future__ import annotations

import queue

import pytest

from synchro.config import Settings
from synchro.control.incident_manager import IncidentManager, IncidentMessage
from synchro.control.incident_scheduler import (
    DEFAULT_PER_HOUR,
    DURATION_RANGE,
    FLOW_KINDS,
    MAX_ACTIVE,
    MIN_GAP_SEC,
    MainEdge,
    gap_range,
    plan_incidents,
)
from synchro.domain.enums import IncidentType
from synchro.domain.incidents import Accident, Breakdown, IncidentSpec, RainShower, RoadWorks
from synchro.domain.network_spec import NetworkSpec, load_network
from synchro.ids import EdgeId, IncidentId
from synchro.runtime.incident_impact import TripSample, impact_of
from tests.fakes.fake_simulator import FakeSimulator

ROAD = (MainEdge("a", (0, 1), 200.0), MainEdge("b", (0,), 40.0))


def town() -> NetworkSpec:
    return load_network(Settings(_env_file=None).networks_dir, "synchro_town")


def test_schedule_is_fixed_by_the_seed() -> None:
    assert plan_incidents(ROAD, 2026, 3600) == plan_incidents(ROAD, 2026, 3600)
    assert plan_incidents(ROAD, 2026, 3600) != plan_incidents(ROAD, 2027, 3600)


ROADS = tuple(MainEdge(name, (0, 1), 100.0) for name in "abcd")


@pytest.mark.parametrize("seed", range(30))
def test_schedule_is_paced(seed: int) -> None:
    plan = plan_incidents(ROADS, seed, 3600)
    assert 6 <= len(plan) <= 8
    assert plan == plan_incidents(ROADS, seed, 3600)
    for earlier, later in zip(plan, plan[1:], strict=False):
        assert later.start_at_sec - earlier.start_at_sec >= MIN_GAP_SEC
    for p in plan:
        active = [
            q for q in plan if q.start_at_sec <= p.start_at_sec < q.start_at_sec + q.duration_sec
        ]
        assert sum(q.type in FLOW_KINDS for q in active) <= MAX_ACTIVE
        assert [q.target_edge_id for q in active].count(p.target_edge_id) == 1


def test_short_runs_and_no_weather_or_closures_in_the_schedule() -> None:
    assert plan_incidents(ROAD, 1, 60) == ()
    kinds = {p.type for seed in range(10) for p in plan_incidents(ROADS, seed, 3600)}
    assert kinds == set(DURATION_RANGE)
    assert IncidentType.ROAD_BLOCKAGE not in kinds and IncidentType.RAIN not in kinds


def test_rate_never_breaks_the_minimum_gap() -> None:
    assert gap_range(DEFAULT_PER_HOUR) == (411, 617)
    assert gap_range(20) == (MIN_GAP_SEC, 216)


def test_road_works_block_one_lane_and_are_removed_after_their_duration() -> None:
    works = RoadWorks(incident_id=IncidentId(9), target_edge_id=EdgeId("eb_j3_e"), duration_sec=600)
    manager, sim = run(works)
    assert sim.stopped and {v[1] for v in sim.stopped.values()} == {0}  # one lane only
    assert {v[0] for v in sim.stopped.values()} == {"works"}
    assert manager.clear_expired(599, sim) == [] and sim.stopped
    assert manager.clear_expired(600, sim) == [works] and not sim.stopped


def run(incident: IncidentSpec) -> tuple[IncidentManager, FakeSimulator]:
    sim = FakeSimulator()
    manager = IncidentManager(town(), scenario_duration_sec=600)
    messages: queue.Queue[IncidentMessage] = queue.Queue()
    messages.put(incident)
    assert manager.apply_pending(messages, sim, incident.start_at_sec) == [incident]
    return manager, sim


@pytest.mark.parametrize(
    ("kind", "extra", "vehicles", "vtype"),
    [(Breakdown, {}, 1, "breakdown"), (Accident, {"vehicles": 3}, 3, "wreck")],
)
def test_stalled_vehicles_are_removed_after_the_duration(
    kind: type[Breakdown] | type[Accident], extra: dict[str, int], vehicles: int, vtype: str
) -> None:
    incident = kind(
        incident_id=IncidentId(1),
        target_edge_id=EdgeId("eb_j3_e"),
        start_at_sec=10,
        duration_sec=60,
        **extra,
    )
    manager, sim = run(incident)
    assert [v[0] for v in sim.stopped.values()] == [vtype] * vehicles
    assert len({v[1] for v in sim.stopped.values()}) == 1  # all in the same lane
    assert manager.clear_expired(69, sim) == [] and sim.stopped
    assert manager.clear_expired(70, sim) == [incident]
    assert not sim.stopped


def test_rain_lasts_for_its_duration() -> None:
    shower = RainShower(
        incident_id=IncidentId(2), target_edge_id=EdgeId("eb_j3_e"), duration_sec=30
    )
    manager, sim = run(shower)
    assert sim.raining
    manager.clear_expired(30, sim)
    assert not sim.raining


def test_windows_are_five_minutes_and_half_open() -> None:
    impact = impact_of(IncidentId(1), 1000, 1100, [], [])
    assert (impact.before.from_sec, impact.before.to_sec) == (700, 1000)
    assert (impact.during.from_sec, impact.during.to_sec) == (1000, 1100)
    assert (impact.after.from_sec, impact.after.to_sec) == (1100, 1400)
    assert impact_of(IncidentId(1), 100, 200, [], []).before.from_sec == 0  # run start
    edge = impact_of(IncidentId(1), 1000, 1100, [TripSample(1000, 4, 9)], [])
    assert (edge.before.trips, edge.during.trips) == (0, 1)


def test_impact_compares_the_three_windows() -> None:
    trips = [TripSample(50, 5, 40), TripSample(250, 25, 70), TripSample(450, 9, 45)]
    queues = [(100.0, 2), (200.0, 10), (400.0, 3)]
    impact = impact_of(IncidentId(1), 200, 400, trips, queues)
    assert (impact.before.waiting_sec, impact.during.waiting_sec, impact.after.waiting_sec) == (
        5,
        25,
        9,
    )
    assert (impact.before.queue_veh, impact.during.queue_veh, impact.after.queue_veh) == (2, 10, 3)
    assert impact.added_waiting_sec == 20
    assert impact_of(IncidentId(1), 600, 700, trips, queues).added_waiting_sec is None
