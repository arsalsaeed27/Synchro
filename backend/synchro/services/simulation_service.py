"""SimulationService (start, stop, pause, speed, history) and IncidentService (live incidents)."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import TypedDict

from sqlalchemy import ColumnElement

from synchro.config import Settings
from synchro.demand_profile import minutes
from synchro.domain.entities import (
    Incident,
    MetricSnapshot,
    PhaseDecisionLog,
    Scenario,
    SimulationRun,
)
from synchro.domain.enums import ControlMode, RunSpeed, RunStatus, Weather
from synchro.domain.incidents import IncidentSpec
from synchro.domain.network_spec import load_network
from synchro.domain.value_objects import ScenarioSpec
from synchro.errors import RunNotActiveError
from synchro.ids import IncidentId, RunId
from synchro.repositories.entity_repositories import (
    DecisionRepository,
    IncidentRepository,
    MetricRepository,
    RunRepository,
    ScenarioRepository,
)
from synchro.runtime.messages import (
    ChangeSpeed,
    Command,
    EndIncident,
    InjectIncident,
    LookAt,
    PauseRun,
    ResumeRun,
    RunJob,
    RunLauncher,
)
from synchro.services.auto_incidents import automatic_incidents, run_weather
from synchro.services.incident_rules import (
    WEATHER_INCIDENTS,
    IncidentData,
    check_no_overlap,
    resolve,
    to_spec,
    validate_target,
    validate_timing,
)
from synchro.services.network_service import NetworkService
from synchro.services.scenario_service import incident_data, incident_row
from synchro.sim.network_facts import network_facts

log = logging.getLogger(__name__)


def scenario_spec(scenario: Scenario, mode: ControlMode) -> ScenarioSpec:
    """The simulation's view of a stored scenario run in ``mode``.

    Coordination is locked to the mode, whatever an older stored row says.
    """
    return ScenarioSpec(
        name=scenario.name,
        network=scenario.network.name,
        demand_type=scenario.demand_type,
        duration_sec=scenario.duration_sec,
        random_seed=scenario.random_seed,
        vehicle_mix=scenario.vehicle_mix,
        coordination_enabled=mode is ControlMode.ADAPTIVE,
        start_min=minutes(scenario.start_time),
    )


class RunOptions(TypedDict):
    """The disruption settings of a run."""

    auto_incidents: bool
    weather: Weather


class SimulationService:
    """Use cases around simulation runs."""

    def __init__(
        self,
        runs: RunRepository,
        scenarios: ScenarioRepository,
        incidents: IncidentRepository,
        decisions: DecisionRepository,
        metrics: MetricRepository,
        launcher: RunLauncher,
        settings: Settings,
    ) -> None:
        self._runs = runs
        self._scenarios = scenarios
        self._incidents = incidents
        self._decisions = decisions
        self._metrics = metrics
        self._launcher = launcher
        self._settings = settings

    # -------------------------------------------------------------------------------- start
    def start_run(
        self,
        scenario_id: int,
        mode: ControlMode,
        speed: RunSpeed,
        user_id: int | None,
        auto_incidents: bool = False,
        weather: Weather = Weather.CLEAR,
    ) -> SimulationRun:
        """Record a QUEUED run and start its worker (404 / 429)."""
        scenario = self._scenarios.require(scenario_id)
        slot = self._launcher.reserve()  # before writing anything: a refused run leaves no row
        try:
            run = self._runs.add(
                SimulationRun(
                    scenario_id=scenario.id,
                    control_mode=mode,
                    status=RunStatus.QUEUED,
                    speed=speed,
                    started_by_id=user_id,
                    auto_incidents=auto_incidents,
                    weather=weather,
                    start_time=scenario.start_time,
                    run_length_sec=scenario.duration_sec,
                    weather_setting=scenario.weather_setting,
                )
            )
            specs = self._copy_scheduled_incidents(scenario, run.id)
            specs += self._add_disruption(scenario, run.id, auto_incidents)
            periods = run_weather(
                load_network(self._settings.networks_dir, scenario.network.name),
                scenario_spec(scenario, mode),
                scenario.weather_setting,
                weather is Weather.RAIN,
            )
            run.weather_periods = [p.to_dict() for p in periods]
            job = replace(
                self._job(run.id, scenario, mode, speed, specs),
                weather=periods,
                live_accidents=auto_incidents,
            )
            # commit before the worker starts: its first events update this row from another thread
            self._runs.session.commit()
        except BaseException:
            self._launcher.release(slot)
            raise
        try:
            self._launcher.launch(job, slot)
        except BaseException as e:
            self._launcher.release(slot)
            run.status = RunStatus.FAILED
            run.error_message = "The simulation worker could not be started"
            run.ended_at = datetime.now(UTC)
            self._runs.session.commit()
            log.error("could not launch run %s: %s", run.id, e)
            raise
        return run

    def _copy_scheduled_incidents(
        self, scenario: Scenario, run_id: int
    ) -> tuple[IncidentSpec, ...]:
        """Each run gets its own rows, so applied/cleared times belong to that run."""
        specs = []
        for template in scenario.incidents:
            data = incident_data(template)
            row = incident_row(data)
            row.run_id = run_id
            self._incidents.add(row)
            specs.append(to_spec(data, row.id))
        return tuple(specs)

    def _add_disruption(
        self, scenario: Scenario, run_id: int, auto: bool
    ) -> tuple[IncidentSpec, ...]:
        """Store the run's automatic incidents, so the schedule can be shown afterwards."""
        if not auto:
            return ()
        network = load_network(self._settings.networks_dir, scenario.network.name)
        specs = []
        planned = automatic_incidents(
            network,
            scenario.random_seed,
            scenario.duration_sec,
            auto,
            self._settings.incidents_per_hour,
        )
        for data in planned:
            data = resolve(data)
            row = incident_row(data)
            row.run_id, row.automatic = run_id, True
            self._incidents.add(row)
            specs.append(to_spec(data, row.id))
        return tuple(specs)

    def _job(
        self,
        run_id: int,
        scenario: Scenario,
        mode: ControlMode,
        speed: RunSpeed,
        incidents: tuple[IncidentSpec, ...],
    ) -> RunJob:
        s = self._settings
        return RunJob(
            run_id=RunId(run_id),
            scenario=scenario_spec(scenario, mode),
            mode=mode,
            speed=speed,
            incidents=incidents,
            sumo_home=s.sumo_home or Path(),
            networks_dir=s.networks_dir,
            runs_dir=s.runs_dir,
            traci_base_port=s.traci_base_port,
            timing=s.timing,
            weights=s.weights,
            preempt_distance_m=s.preempt_distance_m,
        )

    # ------------------------------------------------------------------------------- control
    def _active_run(self, run_id: int) -> SimulationRun:
        run = self._runs.require(run_id)
        if not self._launcher.is_active(RunId(run_id)):
            raise RunNotActiveError(f"Run {run_id} is not running", run_id=RunId(run_id))
        return run

    def look_at(self, run_id: int, x: float, y: float, radius: float) -> None:
        """Tell the worker what a viewer is looking at (404 / 409)."""
        self._active_run(run_id)
        self._launcher.send(RunId(run_id), LookAt(x, y, radius))

    def stop_run(self, run_id: int) -> SimulationRun:
        """Ask the worker to stop (404 / 409)."""
        run = self._active_run(run_id)
        self._launcher.stop(RunId(run_id))
        return run

    def control(
        self, run_id: int, paused: bool | None = None, speed: RunSpeed | None = None
    ) -> SimulationRun:
        """Pause, resume or change the speed of an active run (404 / 409)."""
        run = self._active_run(run_id)
        commands: list[Command] = []
        if speed is not None:
            commands.append(ChangeSpeed(speed))
            run.speed = speed
        if paused is not None:
            commands.append(PauseRun() if paused else ResumeRun())
            run.paused = paused
        for command in commands:
            self._launcher.send(RunId(run_id), command)
        return run

    # ------------------------------------------------------------------------------- history
    def get(self, run_id: int) -> SimulationRun:
        """A run (404)."""
        return self._runs.require(run_id)

    def list(
        self,
        limit: int,
        offset: int,
        scenario_id: int | None = None,
        status: RunStatus | None = None,
    ) -> tuple[Sequence[SimulationRun], int]:
        """Newest runs first, optionally filtered."""
        filters: list[ColumnElement[bool]] = []
        if scenario_id is not None:
            filters.append(SimulationRun.scenario_id == scenario_id)
        if status is not None:
            filters.append(SimulationRun.status == status)
        page = self._runs.list(
            *filters, order_by=(SimulationRun.id.desc(),), limit=limit, offset=offset
        )
        return page, self._runs.count(*filters)

    def decisions(
        self, run_id: int, limit: int, offset: int
    ) -> tuple[Sequence[PhaseDecisionLog], int]:
        """Controller decisions of a run, oldest first."""
        self._runs.require(run_id)
        mine = PhaseDecisionLog.run_id == run_id
        page = self._decisions.list(
            mine,
            order_by=(PhaseDecisionLog.sim_time_sec, PhaseDecisionLog.id),
            limit=limit,
            offset=offset,
        )
        return page, self._decisions.count(mine)

    def metrics(self, run_id: int, limit: int, offset: int) -> tuple[Sequence[MetricSnapshot], int]:
        """Metric samples of a run, oldest first."""
        self._runs.require(run_id)
        mine = MetricSnapshot.run_id == run_id
        page = self._metrics.list(
            mine,
            order_by=(MetricSnapshot.sim_time_sec, MetricSnapshot.id),
            limit=limit,
            offset=offset,
        )
        return page, self._metrics.count(mine)

    def incidents(self, run_id: int) -> Sequence[Incident]:
        """Scheduled and injected incidents of a run."""
        self._runs.require(run_id)
        return [i for i in self._incidents.of_run(run_id) if i.type not in WEATHER_INCIDENTS]


class IncidentService:
    """Inject and clear incidents while a simulation runs."""

    def __init__(
        self,
        runs: RunRepository,
        incidents: IncidentRepository,
        networks: NetworkService,
        launcher: RunLauncher,
        settings: Settings,
    ) -> None:
        self._runs = runs
        self._incidents = incidents
        self._networks = networks
        self._launcher = launcher
        self._settings = settings

    def inject(self, run_id: int, data: IncidentData) -> Incident:
        """Apply an incident from the next step (404, 409 not running or overlap, 422)."""
        run = self._runs.require(run_id)
        if run.status is not RunStatus.RUNNING or not self._launcher.is_active(RunId(run_id)):
            raise RunNotActiveError(f"Run {run_id} is not running", run_id=RunId(run_id))
        scenario = run.scenario
        # "now" is the last simulation time the worker reported
        data = resolve(
            IncidentData(
                data.type,
                data.target_edge_id,
                max(run.sim_time_sec, data.start_at_sec),
                data.duration_sec,
                data.severity,
                data.lane_index,
            )
        )
        validate_timing(data, scenario.duration_sec, self._settings.timing)
        network = self._networks.simulation_spec(scenario.network_id)
        facts = network_facts(network.net_file)
        validate_target(data, network, facts)
        live = [
            incident_data(i)
            for i in self._incidents.of_run(run_id)
            if i.cleared_at is None and i.rejected_reason is None
        ]
        check_no_overlap(data, live, facts)
        row = incident_row(data)
        row.run_id = run_id
        self._incidents.add(row)
        self._incidents.session.commit()  # the worker's "applied" event updates this row
        self._launcher.send(RunId(run_id), InjectIncident(to_spec(data, row.id)))
        return row

    def clear(self, incident_id: int) -> Incident:
        """End an incident of a running simulation (404 / 409)."""
        row = self._incidents.require(incident_id)
        if row.run_id is None:
            raise RunNotActiveError("This incident is a scenario's schedule, not a live one")
        run = self._runs.require(row.run_id)
        if run.status is not RunStatus.RUNNING or not self._launcher.is_active(RunId(run.id)):
            raise RunNotActiveError(f"Run {run.id} is not running", run_id=RunId(run.id))
        if row.cleared_at is not None or row.rejected_reason is not None:
            raise RunNotActiveError(f"Incident {incident_id} is already over", run_id=RunId(run.id))
        if row.applied_at is None:  # never started: the worker will not report it
            row.cleared_at = run.sim_time_sec
            self._incidents.session.commit()
        self._launcher.send(RunId(run.id), EndIncident(IncidentId(incident_id)))
        return row
