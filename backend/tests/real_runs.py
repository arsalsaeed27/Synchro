"""Jobs for real (SUMO) worker processes."""

from __future__ import annotations

from pathlib import Path

from synchro.config import get_settings
from synchro.domain.enums import ControlMode, DemandType, RunSpeed
from synchro.domain.value_objects import ScenarioSpec
from synchro.ids import RunId
from synchro.runtime.messages import RunJob
from synchro.runtime.process_events import ProcessRunListener


class FrameCounter(ProcessRunListener):
    """Remembers what the worker said."""

    def __init__(self) -> None:
        self.frames: list[dict[str, object]] = []
        self.stopped: list[int] = []
        self.failures: list[str] = []

    def on_frame(self, frame: dict[str, object]) -> None:
        self.frames.append(frame)

    def on_stopped(self, sim_time_sec: int) -> None:
        self.stopped.append(sim_time_sec)

    def on_failed(self, message: str) -> None:
        self.failures.append(message)


def real_job(runs_dir: Path, *, run_id: int, port: int) -> RunJob:
    """A slow (1x) run on the demo junction, so that it is still going when the test acts."""
    settings = get_settings()
    return RunJob(
        run_id=RunId(run_id),
        scenario=ScenarioSpec("orphan", "demo_junction", DemandType.ROUTINE, 600, 1),
        mode=ControlMode.ADAPTIVE,
        speed=RunSpeed.X1,
        incidents=(),
        sumo_home=settings.require_sumo_home(),
        networks_dir=settings.networks_dir,
        runs_dir=runs_dir,
        traci_base_port=port,
        timing=settings.timing,
        weights=settings.weights,
        preempt_distance_m=settings.preempt_distance_m,
    )
