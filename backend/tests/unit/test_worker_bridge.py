"""WorkerBridge: commands, pause, speed, frames and events, with the fake simulator."""

from __future__ import annotations

import queue
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from synchro.control.controller_factory import ControllerFactory
from synchro.domain.enums import ControlMode, DemandType, RunSpeed
from synchro.domain.incidents import LaneClosure
from synchro.domain.value_objects import (
    ScenarioSpec,
    ScoreWeights,
    TimingLimits,
)
from synchro.errors import UnknownMessageError
from synchro.ids import EdgeId, IncidentId, RunId, TlsId
from synchro.runtime.messages import (
    ChangeSpeed,
    Command,
    DecisionMade,
    EndIncident,
    Event,
    FrameProduced,
    IncidentChanged,
    IncidentRejected,
    InjectIncident,
    MetricsSampled,
    PauseRun,
    ResumeRun,
    RunFinished,
    RunJob,
    StateChanged,
    StopRun,
)
from synchro.runtime.simulation_runner import RunRequest, SimulationRunner
from synchro.runtime.worker import StopRequested, WorkerBridge, execute_job, worker_settings
from tests.fakes.fake_simulator import FakeSimulator, make_network

C = TlsId("C")
LIMITS = TimingLimits()


def job() -> RunJob:
    return RunJob(
        run_id=RunId(5),
        scenario=ScenarioSpec("s", "fake", DemandType.ROUTINE, 60, 1),
        mode=ControlMode.ADAPTIVE,
        speed=RunSpeed.MAX,
        incidents=(),
        sumo_home=Path("sumo"),
        networks_dir=Path("nets"),
        runs_dir=Path("runs"),
        traci_base_port=8900,
        timing=LIMITS,
        weights=ScoreWeights(),
        preempt_distance_m=150.0,
    )


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        self.now += 0.2  # every call is later than the frame interval
        return self.now


class Rig:
    def __init__(self, script: dict[int, list[Command]] | None = None) -> None:
        self.commands: queue.Queue[Command] = queue.Queue()
        self.events: list[Event] = []
        self.alive = True
        self.sim = FakeSimulator(rates={C: {"E": 0.3, "N": 0.2}})
        self.bridge = WorkerBridge(
            job(), self.commands, self.emit, self.sim, clock=Clock(), alive=lambda: self.alive
        )
        self.runner = SimulationRunner(
            RunRequest(RunId(5), job().scenario, ControlMode.ADAPTIVE),
            make_network(),
            [Path("x.rou.xml")],
            self.sim,
            ControllerFactory(LIMITS, ScoreWeights()),
            LIMITS,
            listeners=[self.bridge],
        )
        self.bridge.attach(self.runner)
        self.script = script or {}

    def emit(self, event: Event) -> None:
        self.events.append(event)
        if isinstance(event, FrameProduced):
            for command in self.script.pop(int(event.frame["t"]), []):
                self.commands.put(command)

    def of(self, kind: type[Event]) -> list[Any]:
        return [e for e in self.events if isinstance(e, kind)]


def test_events_of_a_whole_run() -> None:
    rig = Rig()
    rig.runner.execute()
    assert len(rig.of(RunFinished)) == 1 and rig.events[-1] is rig.of(RunFinished)[0]
    assert rig.of(DecisionMade)
    samples = [s for e in rig.of(MetricsSampled) for s in e.samples]
    assert [s.sim_time_sec for s in samples] == [10, 20, 30, 40, 50, 60]
    frame = rig.of(FrameProduced)[10].frame
    assert frame["type"] == "snapshot" and frame["t"] == 11.0
    assert set(frame["signals"]["C"]) == {"phase", "stage", "elapsed"}
    assert frame["signals"]["C"]["stage"] in {"G", "Y", "R"}
    assert set(frame["queues"]["C"]) == {"E", "N", "S", "W"}
    assert set(frame["kpis"]) == {"avg_wait", "queued", "throughput_vph", "vehicles"}


def test_stop_ends_the_loop_and_closes_the_simulator() -> None:
    rig = Rig({5: [StopRun()]})
    with pytest.raises(StopRequested):
        rig.runner.execute()
    assert rig.sim.closed and rig.bridge.sim_time == 5 and not rig.of(RunFinished)


def test_a_dead_parent_stops_the_run() -> None:
    rig = Rig()
    rig.alive = False
    with pytest.raises(StopRequested):
        rig.runner.execute()
    assert rig.sim.closed


def test_pause_holds_simulation_time_until_resume() -> None:
    rig = Rig()
    seen_while_paused: list[float] = []

    def alive() -> bool:
        # called once per poll while paused: resume after a few polls
        if rig.bridge._paused:
            seen_while_paused.append(rig.sim.now)
            if len(seen_while_paused) == 3:
                rig.commands.put(ResumeRun())
        return True

    rig.bridge._alive = alive
    rig.script = {5: [PauseRun()]}
    rig.runner.execute()
    assert len(set(seen_while_paused)) == 1  # the simulation did not move
    assert [(s.paused, s.sim_time_sec) for s in rig.of(StateChanged)] == [(True, 5), (False, 5)]
    assert rig.of(RunFinished)


def test_speed_change_repaces() -> None:
    rig = Rig({5: [ChangeSpeed(RunSpeed.X6)]})
    slept: list[float] = []
    rig.runner._sleep = slept.append
    rig.runner._clock = lambda: 0.0
    rig.runner.execute()
    assert rig.runner.speed is RunSpeed.X6
    # pacing is measured from the change at t=5, not from the start of the run
    assert slept and max(slept) == pytest.approx((60 - 5) / 6)


def test_inject_clear_and_rejection() -> None:
    closure = LaneClosure(incident_id=IncidentId(9), target_edge_id=EdgeId("w_in"))
    clash = LaneClosure(incident_id=IncidentId(10), target_edge_id=EdgeId("w_in"))
    rig = Rig(
        {
            5: [InjectIncident(closure)],
            10: [InjectIncident(clash)],
            20: [EndIncident(IncidentId(9))],
        }
    )
    rig.runner.execute()
    changes = [(e.change.incident.incident_id, e.change.state) for e in rig.of(IncidentChanged)]
    assert changes == [(9, "applied"), (9, "cleared")]
    (rejected,) = rig.of(IncidentRejected)
    assert rejected.incident_id == 10 and "already changed" in rejected.reason


def test_unknown_command_raises() -> None:
    @dataclass(frozen=True)
    class Dance(Command):
        pass

    with pytest.raises(UnknownMessageError, match="Dance"):
        Rig().bridge.handle(Dance())


def test_worker_settings_take_only_what_the_job_carries() -> None:
    settings = worker_settings(job())
    assert settings.traci_base_port == 8900 and settings.runs_dir == Path("runs/api/run5")


def test_execute_job_reports_a_failure_as_an_event() -> None:
    events: list[Event] = []
    execute_job(job(), queue.Queue(), events.append, alive=lambda: True)  # no such network
    (failed,) = events
    assert type(failed).__name__ == "RunFailed" and "NotFoundError" in failed.message  # type: ignore[attr-defined]


def test_a_live_incident_lasts_its_whole_duration_even_if_now_was_stale() -> None:
    # the API knows "now" from a column written once a second: here it is 30 s behind
    stale = LaneClosure(
        incident_id=IncidentId(9), target_edge_id=EdgeId("w_in"), start_at_sec=0, duration_sec=20
    )
    rig = Rig({30: [InjectIncident(stale)]})
    rig.runner.execute()
    changes = [(e.change.time_sec, e.change.state) for e in rig.of(IncidentChanged)]
    assert changes == [(31.0, "applied"), (51.0, "cleared")]
    assert rig.of(IncidentChanged)[0].change.incident.start_at_sec == 31
