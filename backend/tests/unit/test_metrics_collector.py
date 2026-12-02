"""MetricsCollector: snapshot sampling and RunSummary maths (SIMULATION.md §8)."""

from __future__ import annotations

import pytest

from synchro.domain.value_objects import CompletedTrip, JunctionState
from synchro.ids import TlsId, VehicleId
from synchro.runtime.events import StepSnapshot
from synchro.runtime.metrics_collector import MetricsCollector

C = TlsId("C")


def snap(t: int, queues: dict[str, int], trips: tuple[CompletedTrip, ...] = ()) -> StepSnapshot:
    waits = {a: 10.0 * q for a, q in queues.items()}
    arrivals = dict.fromkeys(queues, 1)
    state = JunctionState(C, queues, waits, arrivals, 0, 1.0, 2)
    return StepSnapshot(float(t), {C: state}, trips, running=0, departed=0)


def trip(n: int, depart: float, arrival: float, wait: float) -> CompletedTrip:
    return CompletedTrip(VehicleId(f"v{n}"), depart, arrival, wait)


def test_samples_every_10_s_and_excludes_pedestrians() -> None:
    m = MetricsCollector()
    for t in range(1, 31):
        m.on_step(snap(t, {"E": t, "P": 99}))
    assert [s.sim_time_sec for s in m.snapshots] == [10, 20, 30]
    assert [s.queue_length for s in m.snapshots] == [10, 20, 30]
    assert m.snapshots[0].throughput_veh == 10  # one E1 count per step for "E" only
    assert m.snapshots[0].avg_waiting_time_sec == 100.0


def test_summary_maths() -> None:
    m = MetricsCollector()
    m.on_step(snap(10, {"E": 4}, (trip(1, 0, 100, 30), trip(2, 50, 110, 0))))
    m.on_step(snap(20, {"E": 8}, (trip(3, 20, 120, 15),)))
    s = m.summary(duration_sec=1800)
    assert s.vehicles_completed == 3
    assert s.avg_waiting_time_sec == pytest.approx(15.0)
    assert s.avg_travel_time_sec == pytest.approx((100 + 60 + 100) / 3, abs=0.01)
    assert s.avg_queue_length == 6.0
    assert s.max_queue_length == 8
    assert s.throughput_veh == 6  # 3 vehicles in half an hour


def test_empty_run_summary() -> None:
    s = MetricsCollector().summary(duration_sec=60)
    assert (s.vehicles_completed, s.avg_waiting_time_sec, s.max_queue_length) == (0, 0.0, 0)
