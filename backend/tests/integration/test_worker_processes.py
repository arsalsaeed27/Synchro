"""Real worker processes with real SUMO: nothing is left behind, however a run ends."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from synchro.ids import RunId
from synchro.runtime.simulation_manager import SimulationManager
from tests.processes import is_running, sumo_pids, until
from tests.real_runs import FrameCounter, real_job

pytestmark = [pytest.mark.sumo, pytest.mark.integration]

BACKEND = Path(__file__).resolve().parents[2]
Running = tuple[SimulationManager, FrameCounter, set[int]]


@pytest.fixture
def running(tmp_path: Path) -> Iterator[Running]:
    """One real run that has produced frames, plus the SUMO process it started."""
    before = sumo_pids()
    manager = SimulationManager(1)
    counter = FrameCounter()
    manager.configure(1, lambda _job: [counter])
    manager.launch(real_job(tmp_path, run_id=71, port=8940), manager.reserve())
    try:
        until(lambda: counter.frames or counter.failures, 60, "the first frame")
        assert not counter.failures, counter.failures
        started = sumo_pids() - before
        assert len(started) == 1
        yield manager, counter, started
    finally:
        manager.shutdown(timeout=10)


def test_stop_closes_sumo(running: Running) -> None:
    manager, counter, started = running
    worker = manager.process_id(RunId(71))
    assert worker is not None
    manager.stop(RunId(71))
    assert manager.wait(RunId(71), 30)
    assert counter.stopped and not counter.failures
    until(lambda: not sumo_pids() & started, what="SUMO to exit")
    until(lambda: not is_running(worker), what="the worker to exit")


def test_shutdown_closes_sumo(running: Running) -> None:
    manager, counter, started = running
    manager.shutdown(timeout=30)
    assert counter.stopped
    until(lambda: not sumo_pids() & started, what="SUMO to exit")


def test_a_killed_worker_takes_sumo_with_it(running: Running) -> None:
    manager, counter, started = running
    worker = manager.process_id(RunId(71))
    assert worker is not None
    os.kill(worker, signal.SIGTERM)  # on Windows: TerminateProcess, no clean-up code runs
    assert manager.wait(RunId(71), 30)
    assert len(counter.failures) == 1 and counter.failures[0].startswith(
        "The simulation process ended unexpectedly ("
    )
    until(lambda: not sumo_pids() & started, what="SUMO to exit")


def test_a_killed_parent_leaves_nothing_behind(tmp_path: Path) -> None:
    before = sumo_pids()
    # Start the interpreter itself, not the venv launcher: the launcher puts its children in a
    # Windows job object, which would clean up for us and prove nothing.
    executable = sys._base_executable if os.name == "nt" else sys.executable  # type: ignore[attr-defined]
    parent = subprocess.Popen(
        [executable, "-m", "tests.fakes.orphan_parent", str(tmp_path), "8945"],
        cwd=BACKEND,
        env={**os.environ, "__PYVENV_LAUNCHER__": sys.executable},
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert parent.stdout is not None
        worker = int(parent.stdout.readline())
        started = sumo_pids() - before
        assert len(started) == 1 and is_running(worker)
    finally:
        parent.kill()
        parent.wait(10)
    until(lambda: not is_running(worker), what="the orphaned worker to exit")
    until(lambda: not sumo_pids() & started, what="SUMO to exit")
