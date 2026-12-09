"""SimulationManager with real spawned processes running stand-in workers."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from synchro.domain.enums import ControlMode, DemandType, RunSpeed
from synchro.domain.value_objects import RunSummary, ScenarioSpec, ScoreWeights, TimingLimits
from synchro.errors import CapacityExceededError, RunNotActiveError, UnknownMessageError
from synchro.ids import RunId
from synchro.runtime.messages import PauseRun, RunFinished, RunJob
from synchro.runtime.process_events import ProcessRunListener, dispatch
from synchro.runtime.simulation_manager import SimulationManager
from tests.fakes import fake_worker


def job(run_id: int = 1) -> RunJob:
    return RunJob(
        run_id=RunId(run_id),
        scenario=ScenarioSpec("s", "demo_junction", DemandType.ROUTINE, 60, 1),
        mode=ControlMode.ADAPTIVE,
        speed=RunSpeed.MAX,
        incidents=(),
        sumo_home=Path("x"),
        networks_dir=Path("x"),
        runs_dir=Path("x"),
        traci_base_port=8813,
        timing=TimingLimits(),
        weights=ScoreWeights(),
        preempt_distance_m=150.0,
    )


class Recorder(ProcessRunListener):
    def __init__(self) -> None:
        self.frames: list[dict[str, Any]] = []
        self.summaries: list[RunSummary] = []
        self.failures: list[str] = []
        self.stopped: list[int] = []
        self.closed = False

    def on_frame(self, frame: dict[str, object]) -> None:
        self.frames.append(frame)

    def on_run_end(self, summary: RunSummary) -> None:
        self.summaries.append(summary)

    def on_failed(self, message: str) -> None:
        self.failures.append(message)

    def on_stopped(self, sim_time_sec: int) -> None:
        self.stopped.append(sim_time_sec)

    def close(self) -> None:
        self.closed = True


Factory = Any


@pytest.fixture
def make() -> Iterator[Factory]:
    managers: list[SimulationManager] = []

    def build(
        worker: Any, *, max_concurrent: int = 4, grace: float = 30.0
    ) -> tuple[SimulationManager, Recorder]:
        manager = SimulationManager(max_concurrent, worker=worker, stop_grace_sec=grace)
        recorder = Recorder()
        manager.configure(max_concurrent, lambda _job: [recorder])
        managers.append(manager)
        return manager, recorder

    yield build
    for manager in managers:
        manager.shutdown(timeout=5)


def start(manager: SimulationManager, run_id: int = 1) -> None:
    manager.launch(job(run_id), manager.reserve())


def until(condition: Any, timeout: float = 20.0) -> None:
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.05)


def test_events_reach_listeners_and_the_slot_is_freed(make: Factory) -> None:
    manager, seen = make(fake_worker.finishes)
    start(manager)
    assert manager.wait(RunId(1), 30)
    assert seen.summaries == [fake_worker.SUMMARY] and seen.closed
    assert seen.frames[0]["slot"] == 0
    assert not manager.is_active(RunId(1)) and manager.reserve() == 0


def test_commands_then_stop(make: Factory) -> None:
    manager, seen = make(fake_worker.waits_for_stop)
    start(manager)
    until(lambda: seen.frames)
    assert manager.is_active(RunId(1)) and manager.active_runs() == (1,)
    assert manager.process_id(RunId(1)) is not None
    manager.send(RunId(1), PauseRun())
    until(lambda: len(seen.frames) == 2)
    assert seen.frames[1]["got"] == "PauseRun"
    manager.stop(RunId(1))
    assert manager.wait(RunId(1), 30)
    assert seen.stopped == [7] and seen.failures == []
    with pytest.raises(RunNotActiveError):
        manager.stop(RunId(1))


def test_capacity_limit(make: Factory) -> None:
    manager, _ = make(fake_worker.waits_for_stop, max_concurrent=2)
    start(manager, 1)
    start(manager, 2)
    with pytest.raises(CapacityExceededError):
        manager.reserve()
    manager.release(0)  # a slot in use cannot be released from outside
    with pytest.raises(CapacityExceededError):
        manager.reserve()


def test_a_crashed_worker_is_reported(make: Factory) -> None:
    manager, seen = make(fake_worker.crashes)
    start(manager)
    assert manager.wait(RunId(1), 30)
    assert seen.closed and len(seen.failures) == 1
    # the failure says how the worker ended (exit code) and what it last said, to trace it
    assert seen.failures[0].startswith("The simulation process ended unexpectedly (exit code ")
    assert "last event" in seen.failures[0] or "sent no event" in seen.failures[0]


def test_describe_early_end_names_the_exit_code_and_the_last_event() -> None:
    from synchro.runtime.messages import RunStopped

    said = SimulationManager.describe_early_end(-9, RunStopped(run_id=RunId(1), sim_time_sec=351))
    assert (
        said
        == "The simulation process ended unexpectedly (exit code -9; last event RunStopped at 351 s)"
    )
    assert "sent no event" in SimulationManager.describe_early_end(1, None)


def test_a_worker_that_ignores_stop_is_killed(make: Factory) -> None:
    manager, seen = make(fake_worker.ignores_stop, grace=0.5)
    start(manager)
    until(lambda: seen.frames)
    manager.stop(RunId(1))
    assert manager.wait(RunId(1), 20)
    assert seen.failures


def test_shutdown_stops_everything(make: Factory) -> None:
    manager, seen = make(fake_worker.waits_for_stop)
    start(manager, 1)
    start(manager, 2)
    manager.shutdown(timeout=20)
    assert manager.active_runs() == () and len(seen.stopped) == 2


def test_unknown_event_type_raises(make: Factory, caplog: pytest.LogCaptureFixture) -> None:
    with pytest.raises(UnknownMessageError, match="Mystery"):
        dispatch(fake_worker.Mystery(RunId(1)), Recorder())
    manager, seen = make(fake_worker.sends_nonsense)
    with caplog.at_level(logging.ERROR):
        start(manager)
        assert manager.wait(RunId(1), 30)
    assert "a listener failed" in caplog.text
    assert seen.summaries  # the run still finished


def test_dispatch_routes_the_final_event() -> None:
    seen = Recorder()
    dispatch(RunFinished(RunId(1), fake_worker.SUMMARY), seen)
    assert seen.summaries == [fake_worker.SUMMARY]


def test_singleton_and_reset() -> None:
    SimulationManager.reset_instance()
    first = SimulationManager.get_instance()
    assert SimulationManager.get_instance() is first
    assert first.max_concurrent == 4
    SimulationManager.reset_instance()
    assert SimulationManager.get_instance() is not first
    SimulationManager.reset_instance()


def test_launch_failure_closes_listeners() -> None:
    def not_picklable(*_: object) -> None:  # a local function cannot be spawned
        pass

    manager = SimulationManager(worker=not_picklable)
    recorder = Recorder()
    manager.configure(1, lambda _job: [recorder])
    with pytest.raises((AttributeError, TypeError)):
        manager.launch(job(), manager.reserve())
    assert recorder.closed and manager.active_runs() == ()
