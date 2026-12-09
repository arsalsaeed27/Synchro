"""The simulation worker: one OS process per run (started with the "spawn" method).

``run_worker`` is the process entry point. It runs the ordinary SimulationRunner with one extra
listener, the ``WorkerBridge``, which after every step handles the parent's commands and sends back
what happened. Only this process imports ``traci``.

The process ends when the run ends, when it is told to stop, or when the parent process dies; in
every case the runner's context manager closes SUMO.
"""

from __future__ import annotations

import logging
import multiprocessing
import queue
import sys
import time
from collections.abc import Callable, Sequence
from multiprocessing.queues import Queue
from typing import Any, Final

from synchro.config import Settings
from synchro.control.controller_factory import ControllerFactory
from synchro.control.live_accidents import View
from synchro.domain.enums import ControlMode
from synchro.domain.incidents import IncidentEvent, IncidentSpec
from synchro.domain.network_spec import PEDESTRIAN_APPROACH, load_network
from synchro.domain.value_objects import MetricSnapshot, PhaseDecisionLog, RunSummary
from synchro.errors import SynchroError, UnknownMessageError
from synchro.logging_context import LOG_FORMAT, RunIdFilter
from synchro.runtime.events import RunEventListener, StepSnapshot
from synchro.runtime.incident_impact import IncidentImpact
from synchro.runtime.messages import (
    ChangeSpeed,
    Command,
    DecisionMade,
    EndIncident,
    Event,
    FrameProduced,
    ImpactsMeasured,
    IncidentChanged,
    IncidentRejected,
    InjectIncident,
    LookAt,
    MetricsSampled,
    ModeSwitched,
    PauseRun,
    ResumeRun,
    RunFailed,
    RunFinished,
    RunJob,
    RunNote,
    RunStarted,
    RunStopped,
    StateChanged,
    StopRun,
)
from synchro.runtime.simulation_runner import RunRequest, SimulationRunner
from synchro.sim.demand_generator import DemandGenerator
from synchro.sim.traffic_simulator import TrafficSimulator

log = logging.getLogger(__name__)

MIN_FRAME_INTERVAL_SEC: Final = 0.1  # at most 10 snapshots per second (FRONTEND.md)
PAUSE_POLL_SEC: Final = 0.05


class StopRequested(Exception):
    """Control flow: leave the step loop (not an error)."""


def parent_alive() -> bool:
    """Whether the process that started this one still exists (True when there is none)."""
    parent = multiprocessing.parent_process()
    return parent is None or parent.is_alive()


class WorkerBridge(RunEventListener):
    """The runner's link to the parent process: commands in, events out."""

    def __init__(
        self,
        job: RunJob,
        commands: Queue[Command] | queue.Queue[Command],
        emit: Callable[[Event], None],
        simulator: TrafficSimulator,
        *,
        clock: Callable[[], float] = time.monotonic,
        alive: Callable[[], bool] = parent_alive,
    ) -> None:
        self._job = job
        self._commands = commands
        self._emit = emit
        self._simulator = simulator
        self._clock = clock
        self._alive = alive
        self._runner: SimulationRunner | None = None
        self._last_frame = float("-inf")
        self._metrics_sent = 0
        self._paused = False
        self._time = 0

    def attach(self, runner: SimulationRunner) -> None:
        """Give the bridge the runner it controls (needed before the first step)."""
        self._runner = runner

    @property
    def runner(self) -> SimulationRunner:
        """The attached runner."""
        assert self._runner is not None, "attach() the runner first"
        return self._runner

    # ------------------------------------------------------------------------- listener hooks
    def on_step(self, snapshot: StepSnapshot) -> None:
        """Send metrics and a frame, then obey whatever the parent asked for."""
        self._time = int(snapshot.time_sec)
        self._send_metrics()
        now = self._clock()
        if now - self._last_frame >= MIN_FRAME_INTERVAL_SEC:
            self._last_frame = now
            self._emit(FrameProduced(self._job.run_id, self.frame(snapshot)))
        self._obey()

    def on_decision(self, log: PhaseDecisionLog) -> None:
        """Forward the decision."""
        self._emit(DecisionMade(self._job.run_id, log))

    def on_incident_started(self, event: IncidentEvent) -> None:
        """Forward the incident."""
        self._emit(IncidentChanged(self._job.run_id, event))

    def on_incident_ended(self, event: IncidentEvent) -> None:
        """Forward the incident."""
        self._emit(IncidentChanged(self._job.run_id, event))

    def on_incident_rejected(self, incident: IncidentSpec, reason: str) -> None:
        """Tell the parent why an incident did not happen."""
        self._emit(IncidentRejected(self._job.run_id, incident.incident_id, reason))

    def on_run_note(self, note: dict[str, object]) -> None:
        """Forward the note."""
        self._emit(RunNote(self._job.run_id, note))

    def on_mode_switch(self, time_sec: int, mode: ControlMode) -> None:
        """Forward the switch."""
        self._emit(ModeSwitched(self._job.run_id, time_sec, mode))

    def on_incident_impacts(self, impacts: Sequence[IncidentImpact]) -> None:
        """Forward what each incident did."""
        if impacts:
            self._emit(ImpactsMeasured(self._job.run_id, tuple(impacts)))

    def on_run_end(self, summary: RunSummary) -> None:
        """Send the remaining metrics and the summary."""
        self._send_metrics()
        self._emit(RunFinished(self._job.run_id, summary))

    # ------------------------------------------------------------------------------- content
    def _send_metrics(self) -> None:
        samples: tuple[MetricSnapshot, ...] = self.runner.collector.snapshots[self._metrics_sent :]
        if samples:
            self._metrics_sent += len(samples)
            self._emit(MetricsSampled(self._job.run_id, samples))

    def frame(self, snapshot: StepSnapshot) -> dict[str, Any]:
        """The ``snapshot`` message of FRONTEND.md."""
        queues = {tls: dict(state.queues) for tls, state in snapshot.junctions.items()}
        queued = sum(
            n for per in queues.values() for a, n in per.items() if a != PEDESTRIAN_APPROACH
        )
        totals = self.runner.collector.summary(max(1, int(snapshot.time_sec)))
        return {
            "type": "snapshot",
            "t": snapshot.time_sec,
            "vehicles": [
                [v.vehicle_id, round(v.x, 2), round(v.y, 2), round(v.angle_deg, 1), v.vtype,
                 round(v.speed, 2), v.braking]
                for v in self._simulator.vehicle_frames()
            ],  # fmt: skip
            "signals": {
                tls: {"phase": phase, "stage": stage, "elapsed": round(elapsed, 1)}
                for tls, (phase, stage, elapsed) in self.runner.signal_states().items()
            },
            "queues": queues,
            "kpis": {
                "avg_wait": totals.avg_waiting_time_sec,
                "queued": queued,
                "throughput_vph": totals.throughput_veh,
                "vehicles": snapshot.running,
            },
        }

    # ------------------------------------------------------------------------------ commands
    def _obey(self) -> None:
        """Handle every waiting command; stay here while paused."""
        while True:
            if not self._alive():
                log.warning("the API process is gone; stopping the run")
                raise StopRequested
            try:
                command = self._commands.get(block=self._paused, timeout=PAUSE_POLL_SEC)
            except queue.Empty:
                if self._paused:
                    continue
                return
            self.handle(command)

    def handle(self, command: Command) -> None:
        """Apply one command (UnknownMessageError for anything unexpected)."""
        if isinstance(command, StopRun):
            raise StopRequested
        if isinstance(command, PauseRun):
            self._paused = True
        elif isinstance(command, ResumeRun):
            self._paused = False
            self.runner.rebase_pace()
        elif isinstance(command, ChangeSpeed):
            self.runner.set_speed(command.speed)
        elif isinstance(command, InjectIncident):
            self.runner.enqueue_incident(command.incident)
            return
        elif isinstance(command, LookAt):
            if self.runner.accidents is not None:
                self.runner.accidents.view = View(command.x, command.y, command.radius)
            return
        elif isinstance(command, EndIncident):
            self.runner.enqueue_clear(command.incident_id)
            return
        else:
            raise UnknownMessageError(
                f"Unknown command {type(command).__name__}", run_id=self._job.run_id
            )
        self._emit(StateChanged(self._job.run_id, self._paused, self.runner.speed, self._time))

    @property
    def sim_time(self) -> int:
        """Last simulation second seen."""
        return self._time


def worker_settings(job: RunJob) -> Settings:
    """Settings of the worker: only what the job carries (no .env secrets are needed here)."""
    return Settings(
        _env_file=None,
        sumo_home=job.sumo_home,
        networks_dir=job.networks_dir,
        # a folder per run: two runs of one scenario never write the same route file
        runs_dir=job.runs_dir / "api" / f"run{job.run_id}",
        traci_base_port=job.traci_base_port,
        timing=job.timing,
        weights=job.weights,
        preempt_distance_m=job.preempt_distance_m,
    )


def execute_job(
    job: RunJob,
    commands: Queue[Command] | queue.Queue[Command],
    emit: Callable[[Event], None],
    simulator_factory: Callable[[Settings], TrafficSimulator] | None = None,
    alive: Callable[[], bool] = parent_alive,
) -> None:
    """Run one job to a final event: RunFinished, RunStopped or RunFailed (exactly one)."""
    bridge: WorkerBridge | None = None
    try:
        settings = worker_settings(job)
        network = load_network(settings.networks_dir, job.scenario.network)
        routes = DemandGenerator(settings).generate_routes(job.scenario)
        if simulator_factory is None:
            # imported here so that only worker processes ever load traci
            from synchro.sim.sumo_traci_adapter import SumoTraciAdapter

            simulator_factory = SumoTraciAdapter
        simulator = simulator_factory(settings)
        bridge = WorkerBridge(job, commands, emit, simulator, alive=alive)
        runner = SimulationRunner(
            RunRequest(
                job.run_id,
                job.scenario,
                job.mode,
                speed=job.speed,
                worker_index=job.worker_index,
                incidents=job.incidents,
                weather=job.weather,
                live_accidents=job.live_accidents,
            ),
            network,
            [routes],
            simulator,
            ControllerFactory(job.timing, job.weights),
            job.timing,
            listeners=[bridge],
            log_dir=settings.runs_dir / "log",
            preempt_distance_m=job.preempt_distance_m,
        )
        bridge.attach(runner)
        emit(RunStarted(job.run_id, str(routes)))
        runner.execute()
    except StopRequested:
        emit(RunStopped(job.run_id, bridge.sim_time if bridge else 0))
    except SynchroError as e:
        log.error("run %s failed: %s", job.run_id, e.message)
        emit(RunFailed(job.run_id, f"{type(e).__name__}: {e.message}"))
    except Exception as e:  # the parent must hear about every failure, expected or not
        log.exception("run %s failed unexpectedly", job.run_id)
        emit(RunFailed(job.run_id, f"Unexpected {type(e).__name__}; see the server log"))


def run_worker(job: RunJob, commands: Queue[Command], events: Queue[Event]) -> None:
    """Entry point of the worker process (top-level function so that "spawn" can import it)."""
    handler = logging.StreamHandler(sys.stderr)
    handler.addFilter(RunIdFilter())
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    execute_job(job, commands, events.put)
    if not parent_alive():
        events.cancel_join_thread()  # nobody will read: do not wait for the pipe to drain
