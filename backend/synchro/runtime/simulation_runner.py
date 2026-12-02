"""SimulationRunner: the step loop of one run (ARCHITECTURE.md §3, Sequence Diagrams 2b and 3).

Each step: advance the simulator, read every junction, move signal stages along
(green → yellow → all-red → next green), ask the junction's controller for a decision when its
decision time comes, and notify the listeners. Decisions are taken every ``decision_interval_sec``
of green (or after the duration the last command granted, if shorter), so a fixed-timer phase ends
exactly at its planned green and an adaptive green never runs past max green.
"""

from __future__ import annotations

import dataclasses
import logging
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from synchro.control.controller_factory import ControllerFactory
from synchro.control.signal_controller import SignalController
from synchro.domain.enums import ControlMode, RunSpeed
from synchro.domain.network_spec import JunctionSpec, NetworkSpec
from synchro.domain.value_objects import (
    JunctionState,
    PhaseCommand,
    PhaseDecisionLog,
    RunSummary,
    ScenarioSpec,
    TimingLimits,
)
from synchro.errors import SimulationError
from synchro.ids import RunId, TlsId
from synchro.logging_context import current_run_id
from synchro.runtime import debug
from synchro.runtime.events import RunEventListener, StepSnapshot
from synchro.runtime.metrics_collector import MetricsCollector
from synchro.sim.sumo_traci_adapter import SumoSession
from synchro.sim.traffic_simulator import SimulationConfig, TrafficSimulator

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RunRequest:
    """What to run (the SimulationRun entity's inputs, without the database)."""

    run_id: RunId
    scenario: ScenarioSpec
    mode: ControlMode
    speed: RunSpeed = RunSpeed.MAX
    gui: bool = False
    worker_index: int = 0


class Stage(Enum):
    """Signal stage of one junction."""

    GREEN = "GREEN"
    YELLOW = "YELLOW"
    ALL_RED = "ALL_RED"


@dataclass
class _Signal:
    """Runner-side bookkeeping for one junction (mutable, private to the runner)."""

    junction: JunctionSpec
    controller: SignalController
    phase: int = 0  # green phase, or the phase being cleared during YELLOW / ALL_RED
    stage: Stage = Stage.GREEN
    target: int = 0
    stage_until: float = 0.0
    next_decision: float = 0.0
    pending_arrivals: Counter[str] = field(default_factory=Counter)
    clearance: tuple[int, int] = (0, 0)  # (yellow, all-red) of the switch in progress


class SimulationRunner:
    """Runs one scenario with one control mode and reports a RunSummary."""

    def __init__(
        self,
        request: RunRequest,
        network: NetworkSpec,
        route_files: Sequence[Path],
        simulator: TrafficSimulator,
        factory: ControllerFactory,
        limits: TimingLimits,
        listeners: Sequence[RunEventListener] = (),
        log_dir: Path | None = None,
        clock: Callable[[], float] = time.perf_counter,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.request = request
        self.decision_interval_sec = limits.decision_interval
        self._network = network
        self._route_files = tuple(route_files)
        self._simulator = simulator
        self._factory = factory
        self._log_dir = log_dir
        self._clock = clock
        self._sleep = sleep
        self.collector = MetricsCollector()
        # SC: upcasting — MetricsCollector (and later LiveStreamBroadcaster) are stored as their
        # base type; the runner only ever calls RunEventListener methods on them.
        self._listeners: list[RunEventListener] = [self.collector, *listeners]
        self._signals: dict[TlsId, _Signal] = {}

    # ---------------------------------------------------------------------------------- public
    @property
    def controllers(self) -> list[SignalController]:
        """One controller per junction, held as the base type."""
        return [s.controller for s in self._signals.values()]

    def scores_of(self, tls_id: TlsId) -> Mapping[int, float]:
        """Last adaptive phase scores of a junction (TypeError in fixed-timer mode)."""
        return debug.last_scores(self._signals[tls_id].controller)

    def execute(self) -> RunSummary:
        """Run the scenario to its end; returns (and broadcasts) the RunSummary."""
        token = current_run_id.set(self.request.run_id)  # tags every log line of this run
        try:
            return self._execute()
        finally:
            current_run_id.reset(token)

    def _execute(self) -> RunSummary:
        req = self.request
        duration = req.scenario.duration_sec
        # SC: upcasting — list[SignalController] holds AdaptiveController or FixedTimerController.
        controllers: list[SignalController] = [
            self._factory.create(req.mode, j) for j in self._network.junctions
        ]
        self._signals = {
            c.junction.tls_id: _Signal(c.junction, c, next_decision=self.decision_interval_sec)
            for c in controllers
        }
        cfg = SimulationConfig(
            network=self._network,
            route_files=self._route_files,
            seed=req.scenario.random_seed,
            end_time_sec=duration,
            gui=req.gui,
            log_dir=self._log_dir,
            worker_index=req.worker_index,
        )
        log.info(
            "run starts: %s on %s, %s, seed %s, %s s",
            req.mode.value, self._network.name, req.scenario.demand_type.value,
            req.scenario.random_seed, duration,
        )  # fmt: skip
        with SumoSession(self._simulator, cfg) as sim:
            wall_start = self._clock()
            t = 0.0
            while t < duration:
                report = sim.step()
                t = report.time_sec
                states: dict[TlsId, JunctionState] = {}
                for tls, signal in self._signals.items():
                    state = sim.read_junction_state(tls)
                    signal.pending_arrivals.update(state.arrivals)
                    states[tls] = state
                    self._advance(sim, signal, state, t)
                snapshot = StepSnapshot(
                    t, states, report.completed, report.running, report.departed
                )
                for listener in self._listeners:
                    listener.on_step(snapshot)
                self._pace(t, wall_start)
        summary = self.collector.summary(duration)
        for listener in self._listeners:
            listener.on_run_end(summary)
        log.info(
            "run ends: %s vehicles, avg wait %.1f s", summary.vehicles_completed,
            summary.avg_waiting_time_sec,
        )  # fmt: skip
        return summary

    # -------------------------------------------------------------------------------- stages
    def _advance(
        self, sim: TrafficSimulator, signal: _Signal, state: JunctionState, t: float
    ) -> None:
        j = signal.junction
        if signal.stage is Stage.YELLOW and t >= signal.stage_until:
            self._enter_all_red(sim, signal, t)
        elif signal.stage is Stage.ALL_RED and t >= signal.stage_until:
            self._enter_green(sim, signal, t)
        elif signal.stage is Stage.GREEN and t >= signal.next_decision:
            if state.current_phase != signal.phase:
                raise SimulationError(
                    f"{j.tls_id}: simulator shows phase {state.current_phase}, runner expects "
                    f"{signal.phase}",
                    run_id=self.request.run_id,
                )
            decision_state = dataclasses.replace(state, arrivals=dict(signal.pending_arrivals))
            signal.pending_arrivals.clear()
            # SC: dynamic binding — decide() resolves at run time to AdaptiveController.decide or
            # FixedTimerController.decide depending on the object (Java: virtual method call).
            cmd = signal.controller.decide(decision_state, int(t))
            self._record(signal, state, cmd, t)
            if cmd.action == "SWITCH":
                signal.target = cmd.target_phase
                signal.clearance = (cmd.yellow_sec, cmd.all_red_sec)
                self._enter_yellow(sim, signal, t)
            else:
                signal.next_decision = t + max(1, cmd.duration_sec)

    def _enter_yellow(self, sim: TrafficSimulator, signal: _Signal, t: float) -> None:
        yellow, _ = signal.clearance
        if yellow <= 0:
            self._enter_all_red(sim, signal, t)
            return
        sim.set_phase(signal.junction.tls_id, signal.junction.phases[signal.phase].yellow_index)
        signal.stage, signal.stage_until = Stage.YELLOW, t + yellow

    def _enter_all_red(self, sim: TrafficSimulator, signal: _Signal, t: float) -> None:
        _, all_red = signal.clearance
        if all_red <= 0:
            self._enter_green(sim, signal, t)
            return
        sim.set_phase(signal.junction.tls_id, signal.junction.phases[signal.phase].all_red_index)
        signal.stage, signal.stage_until = Stage.ALL_RED, t + all_red

    def _enter_green(self, sim: TrafficSimulator, signal: _Signal, t: float) -> None:
        signal.phase = signal.target
        sim.set_phase(signal.junction.tls_id, signal.junction.phases[signal.phase].green_index)
        signal.stage = Stage.GREEN
        signal.next_decision = t + self.decision_interval_sec

    def _record(self, signal: _Signal, state: JunctionState, cmd: PhaseCommand, t: float) -> None:
        entry = PhaseDecisionLog(
            sim_time_sec=int(t),
            tls_id=signal.junction.tls_id,
            action=cmd.action,
            from_phase=state.current_phase,
            to_phase=cmd.target_phase,
            green_sec=state.elapsed_green_sec,
            reason=cmd.reason,
        )
        log.debug("t=%s %s %s", entry.sim_time_sec, entry.tls_id, entry.reason)
        for listener in self._listeners:
            listener.on_decision(entry)

    def _pace(self, t: float, wall_start: float) -> None:
        factor = self.request.speed.factor
        if factor is None:
            return
        delay = wall_start + t / factor - self._clock()
        if delay > 0:
            self._sleep(delay)
