"""Incident value objects and the runner's incident event wiring (with a stub incident source)."""

from __future__ import annotations

import dataclasses
import queue
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path

import pytest

from synchro.control.controller_factory import ControllerFactory
from synchro.control.incident_manager import IncidentMessage
from synchro.domain.enums import ControlMode, DemandType, IncidentType
from synchro.domain.incidents import (
    Accident,
    Breakdown,
    DemandSurge,
    EmergencyVehicle,
    IncidentEvent,
    IncidentSpec,
    LaneClosure,
    LocalRain,
    RainShower,
    RoadWorks,
    Smog,
    SpeedRestriction,
)
from synchro.domain.value_objects import RunSummary, ScenarioSpec, ScoreWeights, TimingLimits
from synchro.errors import DomainValidationError, InvalidTargetError
from synchro.ids import EdgeId, IncidentId, RunId, TlsId, VehicleId
from synchro.runtime.events import RunEventListener, StepSnapshot
from synchro.runtime.simulation_runner import IncidentSource, RunRequest, SimulationRunner
from synchro.sim.traffic_simulator import TrafficSimulator
from tests.fakes.fake_simulator import FakeSimulator, make_network

E = EdgeId("w_in")
IID = IncidentId(1)


def closure(**kw: int) -> LaneClosure:
    return LaneClosure(incident_id=IID, target_edge_id=E, **kw)


# ----------------------------------------------------------------------------- value objects
def test_incidents_share_a_base_and_have_a_type() -> None:
    classes = (LaneClosure, RoadWorks, SpeedRestriction, DemandSurge, EmergencyVehicle)
    kinds = {c.kind for c in (*classes, Breakdown, Accident, RainShower, LocalRain, Smog)}
    assert kinds == set(IncidentType) - {IncidentType.ROAD_BLOCKAGE}  # old rows only
    assert closure(start_at_sec=10, duration_sec=60).end_at_sec == 70
    assert isinstance(closure(), IncidentSpec)


def test_incidents_are_frozen() -> None:
    incident = closure()
    with pytest.raises(dataclasses.FrozenInstanceError):
        incident.duration_sec = 1  # type: ignore[misc]
    assert dataclasses.replace(incident, duration_sec=5).duration_sec == 5


@pytest.mark.parametrize(
    "factory",
    [
        lambda: closure(duration_sec=0),
        lambda: closure(start_at_sec=-1),
        lambda: closure(lane_index=-1),
        lambda: LaneClosure(incident_id=IID, target_edge_id=EdgeId("")),
        lambda: SpeedRestriction(incident_id=IID, target_edge_id=E, max_speed_mps=0.0),
        lambda: DemandSurge(incident_id=IID, target_edge_id=E, severity=1.0),
    ],
)
def test_invalid_incidents_are_rejected(factory: object) -> None:
    with pytest.raises(DomainValidationError):
        factory()  # type: ignore[operator]


# ------------------------------------------------------------------------------ the runner
class StubSource:
    """Applies queued incidents at their start time, clears them at their end."""

    def __init__(self) -> None:
        self.rejected: list[tuple[IncidentSpec, str]] = []
        self.waiting: list[IncidentSpec] = []
        self.active: list[IncidentSpec] = []
        self.restored_all = 0

    def apply_pending(
        self, incident_queue: queue.Queue[IncidentMessage], sim: TrafficSimulator, t: float
    ) -> Sequence[IncidentSpec]:
        while not incident_queue.empty():
            message = incident_queue.get()
            assert isinstance(message, IncidentSpec)
            self.waiting.append(message)
        due = [i for i in self.waiting if i.start_at_sec <= t]
        self.waiting = [i for i in self.waiting if i not in due]
        self.active += due
        return due

    def clear_expired(self, t: float, sim: TrafficSimulator) -> Sequence[IncidentSpec]:
        done = [i for i in self.active if i.end_at_sec <= t]
        self.active = [i for i in self.active if i not in done]
        return done

    def restore_all(self, sim: TrafficSimulator) -> Sequence[IncidentSpec]:
        self.restored_all += 1
        done, self.active = self.active, []
        return done

    def validate(self, incident: IncidentSpec) -> None:
        pass

    def maintain(self, t: float, sim: TrafficSimulator, arrived: Collection[VehicleId]) -> None:
        pass

    def get_capacity_factors(self, tls_id: TlsId) -> Mapping[str, float]:
        return {}

    def emergency_approach(self, tls_id: TlsId) -> str | None:
        return None

    def emergency_alert(self, tls_id: TlsId) -> None:
        return None

    def notes(self, tls_id: TlsId) -> tuple[str, ...]:
        return ()


class Recorder(RunEventListener):
    def __init__(self) -> None:
        self.events: list[IncidentEvent] = []

    def on_step(self, snapshot: StepSnapshot) -> None:
        pass

    def on_run_end(self, summary: RunSummary) -> None:
        pass

    def on_incident_started(self, event: IncidentEvent) -> None:
        self.events.append(event)

    def on_incident_ended(self, event: IncidentEvent) -> None:
        self.events.append(event)


def runner(
    source: IncidentSource | None, recorder: Recorder, sim: FakeSimulator, duration: int = 100
) -> SimulationRunner:
    limits = TimingLimits()
    return SimulationRunner(
        RunRequest(
            RunId(3),
            ScenarioSpec("t", "fake", DemandType.ROUTINE, duration, 1),
            ControlMode.FIXED_TIMER,
        ),
        make_network(),
        [Path("fake.rou.xml")],
        sim,
        ControllerFactory(limits, ScoreWeights()),
        limits,
        listeners=[recorder],
        incidents=source,
    )


def test_started_and_ended_events_reach_listeners() -> None:
    source, rec = StubSource(), Recorder()
    run = runner(source, rec, FakeSimulator())
    short = closure(start_at_sec=10, duration_sec=20)
    long = dataclasses.replace(short, incident_id=IncidentId(2), duration_sec=500)
    run.enqueue_incident(short)
    run.enqueue_incident(long)
    run.execute()
    assert [(e.time_sec, e.incident.incident_id, e.state) for e in rec.events] == [
        (10.0, 1, "applied"),
        (10.0, 2, "applied"),
        (30.0, 1, "cleared"),
        (100.0, 2, "cleared"),  # still active at the end: restored by the finally block
    ]
    assert source.restored_all == 1
    assert run.collector.incident_events == tuple(rec.events)


def test_incidents_are_restored_even_when_the_run_crashes() -> None:
    source, rec = StubSource(), Recorder()
    run = runner(source, rec, FakeSimulator(fail_on_step=20))
    run.enqueue_incident(closure(start_at_sec=5, duration_sec=500))
    with pytest.raises(RuntimeError, match="simulated crash"):
        run.execute()
    assert source.restored_all == 1
    assert [e.state for e in rec.events] == ["applied", "cleared"]


def test_enqueue_rejects_an_unknown_target() -> None:
    elsewhere = LaneClosure(incident_id=IID, target_edge_id=EdgeId("elsewhere"))
    with pytest.raises(InvalidTargetError, match="not in network"):
        runner(None, Recorder(), FakeSimulator()).enqueue_incident(elsewhere)
