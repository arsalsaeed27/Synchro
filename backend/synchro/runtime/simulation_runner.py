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
import queue
import time
from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import Enum
from functools import partial
from pathlib import Path
from typing import Protocol

from synchro.control.controller_factory import ControllerFactory
from synchro.control.coordination_module import CoordinationModule
from synchro.control.incident_manager import PREEMPT_DISTANCE_M, IncidentManager, IncidentMessage
from synchro.control.live_accidents import CHECK_SEC, LASTS_SEC, AccidentGenerator
from synchro.control.signal_controller import IncidentView, SignalController
from synchro.control.weather_driver import WeatherDriver
from synchro.demand_profile import low_demand_switches
from synchro.domain.enums import ControlMode, RunSpeed
from synchro.domain.incidents import ClearIncident, IncidentEvent, IncidentSpec, IncidentState
from synchro.domain.network_spec import JunctionSpec, NetworkSpec
from synchro.domain.value_objects import (
    JunctionState,
    PhaseCommand,
    PhaseDecisionLog,
    RunSummary,
    ScenarioSpec,
    TimingLimits,
)
from synchro.domain.weather import WeatherPeriod
from synchro.errors import SimulationError, SynchroError
from synchro.ids import IncidentId, RunId, TlsId, VehicleId
from synchro.logging_context import current_run_id
from synchro.runtime import debug
from synchro.runtime.events import RunEventListener, StepSnapshot
from synchro.runtime.metrics_collector import MetricsCollector
from synchro.sim.route_files import read_planned_trips
from synchro.sim.session import SumoSession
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
    incidents: tuple[IncidentSpec, ...] = ()  # the scenario's scheduled incidents
    weather: tuple[WeatherPeriod, ...] = ()
    live_accidents: bool = False  # accidents between real vehicles, likelier where watched


class IncidentSource(IncidentView, Protocol):
    """Applies and clears incidents on a running simulator (implemented by IncidentManager)."""

    rejected: list[tuple[IncidentSpec, str]]

    def validate(self, incident: IncidentSpec) -> None:
        """Reject an impossible incident (InvalidTargetError) before it is queued."""
        ...

    def apply_pending(
        self, incident_queue: queue.Queue[IncidentMessage], sim: TrafficSimulator, t: float
    ) -> Sequence[IncidentSpec]:
        """Take new messages off the queue; apply those that are due. Return the applied ones."""
        ...

    def maintain(self, t: float, sim: TrafficSimulator, arrived: Collection[VehicleId]) -> None:
        """Per-step work of the active incidents."""
        ...

    def clear_expired(self, t: float, sim: TrafficSimulator) -> Sequence[IncidentSpec]:
        """Undo incidents whose time is over; return them."""
        ...

    def restore_all(self, sim: TrafficSimulator) -> Sequence[IncidentSpec]:
        """Undo every incident still active (end of run, or failure)."""
        ...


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
    preempting: bool = False  # an emergency vehicle was approaching at the last step
    all_red_since: float = 0.0
    stage_since: float = 0.0  # when the current stage began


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
        incidents: IncidentSource | None = None,
        preempt_distance_m: float = PREEMPT_DISTANCE_M,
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
        self._incidents: IncidentSource = (
            incidents
            if incidents is not None
            else IncidentManager(
                network,
                scenario_duration_sec=request.scenario.duration_sec,
                planned_trips=partial(read_planned_trips, self._route_files),
                preempt_distance_m=preempt_distance_m,
            )
        )
        self.coordination: CoordinationModule | None = None
        wanted = request.scenario.coordination_enabled and request.mode is ControlMode.ADAPTIVE
        if wanted and len(network.junctions) >= 2:
            self.coordination = CoordinationModule(network, arrival_weight=factory.weights.arrivals)
        self._now = 0.0  # simulation time of the last step (read by enqueue_incident)
        # thread-safe: another thread (the API process in M3) may put incidents while we run
        self.incident_queue: queue.Queue[IncidentMessage] = queue.Queue()
        for incident in request.incidents:
            self.enqueue_incident(incident)
        self._speed = request.speed
        self._pace_wall = 0.0  # pacing reference: wall clock ...
        self._pace_sim = 0.0  # ... and the simulation time it corresponds to
        self._rejected_seen = 0
        self._weather = WeatherDriver(request.weather)
        self.accidents = (
            AccidentGenerator(request.scenario.random_seed) if request.live_accidents else None
        )
        # adaptive runs only: (second, low demand) changes and the two controllers per junction
        self._switches = (
            list(low_demand_switches(request.scenario.start_min, request.scenario.duration_sec))
            if request.mode is ControlMode.ADAPTIVE
            else []
        )
        self._adaptive: dict[TlsId, SignalController] = {}
        self._fixed: dict[TlsId, SignalController] = {}

    # ---------------------------------------------------------------------------------- public
    def enqueue_incident(self, incident: IncidentSpec) -> None:
        """Add an incident; it takes effect at the first step at or after its start time.

        Added to a running simulation, a start time that has already passed means "now": the
        incident still lasts its whole duration. Raises InvalidTargetError at once when the
        incident targets an unknown road.
        """
        self._incidents.validate(incident)
        # the caller's idea of "now" may be old; expiry is counted from start_at_sec
        next_step = int(self._now) + 1
        if self._now > 0 and incident.start_at_sec < next_step:
            incident = replace(incident, start_at_sec=next_step)
        self.incident_queue.put(incident)

    def enqueue_clear(self, incident_id: IncidentId) -> None:
        """Ask for an incident to end early."""
        self.incident_queue.put(ClearIncident(incident_id))

    def set_speed(self, speed: RunSpeed) -> None:
        """Change the pacing from now on (call between steps)."""
        self._speed = speed
        self.rebase_pace()

    def rebase_pace(self) -> None:
        """Pace from this moment: after a pause the run must not race to catch up."""
        self._pace_wall, self._pace_sim = self._clock(), self._now

    @property
    def speed(self) -> RunSpeed:
        """The pacing currently in force."""
        return self._speed

    def signal_states(self) -> dict[TlsId, tuple[str, str, float]]:
        """Per junction: (phase name, stage "G" | "Y" | "R", seconds in this stage)."""
        letters = {Stage.GREEN: "G", Stage.YELLOW: "Y", Stage.ALL_RED: "R"}
        return {
            tls: (
                s.junction.phases[s.phase].name,
                letters[s.stage],
                max(0.0, self._now - s.stage_since),
            )
            for tls, s in self._signals.items()
        }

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
            self._factory.create(
                req.mode,
                j,
                incidents=self._incidents,
                coordination=(
                    self.coordination.for_junction(j.tls_id) if self.coordination else None
                ),
            )
            for j in self._network.junctions
        ]
        self._signals = {
            c.junction.tls_id: _Signal(c.junction, c, next_decision=self.decision_interval_sec)
            for c in controllers
        }
        self._adaptive = {c.junction.tls_id: c for c in controllers}
        self._fixed = {
            j.tls_id: self._factory.create(ControlMode.FIXED_TIMER, j)
            for j in self._network.junctions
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
            t = 0.0
            self.rebase_pace()
            if self.coordination is not None:
                for tls in self._signals:
                    self.coordination.record_green(tls, 0, t)
            try:
                while t < duration:
                    report = sim.step()
                    t = self._now = report.time_sec
                    self._follow_demand(t)
                    self._weather.update(sim, t)
                    self._maybe_crash(sim, int(t))
                    self._update_incidents(sim, t, [c.vehicle_id for c in report.completed])
                    self._share_network_state(sim, t)
                    states: dict[TlsId, JunctionState] = {}
                    for tls, signal in self._signals.items():
                        state = sim.read_junction_state(tls)
                        signal.pending_arrivals.update(state.arrivals)
                        states[tls] = state
                        self._advance(sim, signal, state, t)
                    snapshot = StepSnapshot(
                        t, states, report.completed, report.running, report.departed, report.towed
                    )
                    for listener in self._listeners:
                        listener.on_step(snapshot)
                    self._pace(t)
            finally:
                # SC: exception handling — try/finally: whatever ends the loop, the network is
                # put back before SUMO is closed.
                self._restore_incidents(sim, t)
        summary = self.collector.summary(duration)
        impacts = self.collector.impacts()
        for listener in self._listeners:
            listener.on_incident_impacts(impacts)
        for listener in self._listeners:
            listener.on_run_end(summary)
        log.info(
            "run ends: %s vehicles, avg wait %.1f s", summary.vehicles_completed,
            summary.avg_waiting_time_sec,
        )  # fmt: skip
        return summary

    # ---------------------------------------------------------------------------- accidents
    def _maybe_crash(self, sim: TrafficSimulator, t: int) -> None:
        if (
            self.accidents is None
            or t % CHECK_SEC
            or not isinstance(self._incidents, IncidentManager)
        ):
            return
        crash = self.accidents.decide(
            t, sim.crash_candidates(), self._incidents.blocking(t, LASTS_SEC[1])
        )
        if crash is not None:
            self.incident_queue.put(crash)

    # ------------------------------------------------------------------------- time of day
    def _follow_demand(self, t: float) -> None:
        """Fixed timer while demand is low, adaptive otherwise."""
        while self._switches and self._switches[0][0] <= t:
            at, low = self._switches.pop(0)
            chosen = self._fixed if low else self._adaptive
            mode = ControlMode.FIXED_TIMER if low else ControlMode.ADAPTIVE
            if all(s.controller is chosen[tls] for tls, s in self._signals.items()):
                continue
            for tls, signal in self._signals.items():
                signal.controller = chosen[tls]
            log.info("t=%s control: %s (%s demand)", at, mode.value, "low" if low else "normal")
            for listener in self._listeners:
                listener.on_mode_switch(at, mode)

    # --------------------------------------------------------------------------- coordination
    def _share_network_state(self, sim: TrafficSimulator, t: float) -> None:
        """Give the controllers that decide in this step a fresh network measurement."""
        if self.coordination is None:
            return
        due = [s for s in self._signals.values() if s.stage is Stage.GREEN and t >= s.next_decision]
        if not due:
            return
        net = sim.read_network_state()
        for signal in due:
            signal.controller.observe_network(net)

    # ----------------------------------------------------------------------------- incidents
    def _update_incidents(
        self, sim: TrafficSimulator, t: float, arrived: Collection[VehicleId]
    ) -> None:
        # clear first, so a new incident may reuse a lane freed in the same second
        self._notify_incidents(self._incidents.clear_expired(t, sim), "cleared", t)
        applied = self._incidents.apply_pending(self.incident_queue, sim, t)
        self._notify_incidents(applied, "applied", t)
        for incident, reason in self._incidents.rejected[self._rejected_seen :]:
            self._rejected_seen += 1
            for listener in self._listeners:
                listener.on_incident_rejected(incident, reason)
        self._incidents.maintain(t, sim, arrived)
        notes = getattr(self._incidents, "run_notes", None)
        while notes:
            note = notes.pop(0)
            for listener in self._listeners:
                listener.on_run_note(note)

    def _restore_incidents(self, sim: TrafficSimulator, t: float) -> None:
        try:
            self._notify_incidents(self._incidents.restore_all(sim), "cleared", t)
        except SynchroError:
            # the simulator is probably gone; do not hide the error that got us here
            log.exception("could not restore incidents at the end of the run")

    def _notify_incidents(
        self, incidents: Sequence[IncidentSpec], state: IncidentState, t: float
    ) -> None:
        for incident in incidents:
            log.info("t=%s incident %s: %s", int(t), state, incident.describe())
            event = IncidentEvent(t, incident, state)
            for listener in self._listeners:
                if state == "applied":
                    listener.on_incident_started(event)
                else:
                    listener.on_incident_ended(event)

    # -------------------------------------------------------------------------------- stages
    def _advance(
        self, sim: TrafficSimulator, signal: _Signal, state: JunctionState, t: float
    ) -> None:
        j = signal.junction
        self._watch_emergency(sim, signal, state, t)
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

    def _watch_emergency(
        self, sim: TrafficSimulator, signal: _Signal, state: JunctionState, t: float
    ) -> None:
        """React to an ambulance at once instead of waiting for the next decision time.

        Green: decide now (when it appears, and again when it has passed, to recover). Yellow or
        all-red: never cut the clearance; only change what comes after it, and lengthen the
        all-red if pedestrians need more time.
        """
        wanted = signal.controller.emergency_phase(state)
        if (wanted is not None) != signal.preempting:
            signal.preempting = wanted is not None
            if signal.stage is Stage.GREEN:
                signal.next_decision = t
                if self.coordination is not None:  # an unscheduled decision needs fresh data too
                    signal.controller.observe_network(sim.read_network_state())
        if wanted is None or signal.stage is Stage.GREEN:
            return
        clearing = dataclasses.replace(state, current_phase=signal.phase)
        cmd = signal.controller.redirect_clearance(clearing)
        if cmd is None:
            return
        # Nothing to do only if the transition already leads to the ambulance's phase AND its
        # clearance is long enough: leaving WALK needs more than a normal switch gave (BUG-008).
        if signal.target == cmd.target_phase and signal.clearance[1] >= cmd.all_red_sec:
            return
        self._record(signal, clearing, cmd, t)
        signal.target = cmd.target_phase
        signal.clearance = (signal.clearance[0], max(signal.clearance[1], cmd.all_red_sec))
        if signal.stage is Stage.ALL_RED:
            signal.stage_until = max(signal.stage_until, signal.all_red_since + signal.clearance[1])

    def _enter_yellow(self, sim: TrafficSimulator, signal: _Signal, t: float) -> None:
        yellow, _ = signal.clearance
        if yellow <= 0:
            self._enter_all_red(sim, signal, t)
            return
        sim.set_phase(signal.junction.tls_id, signal.junction.phases[signal.phase].yellow_index)
        signal.stage, signal.stage_until = Stage.YELLOW, t + yellow
        signal.stage_since = t

    def _enter_all_red(self, sim: TrafficSimulator, signal: _Signal, t: float) -> None:
        _, all_red = signal.clearance
        if all_red <= 0:
            self._enter_green(sim, signal, t)
            return
        sim.set_phase(signal.junction.tls_id, signal.junction.phases[signal.phase].all_red_index)
        signal.stage, signal.stage_until = Stage.ALL_RED, t + all_red
        signal.all_red_since = signal.stage_since = t

    def _enter_green(self, sim: TrafficSimulator, signal: _Signal, t: float) -> None:
        signal.phase = signal.target
        sim.set_phase(signal.junction.tls_id, signal.junction.phases[signal.phase].green_index)
        signal.stage, signal.stage_since = Stage.GREEN, t
        signal.next_decision = t + self.decision_interval_sec
        if self.coordination is not None:
            self.coordination.record_green(signal.junction.tls_id, signal.phase, t)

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

    def _pace(self, t: float) -> None:
        factor = self._speed.factor
        if factor is None:
            return
        delay = self._pace_wall + (t - self._pace_sim) / factor - self._clock()
        if delay > 0:
            self._sleep(delay)
