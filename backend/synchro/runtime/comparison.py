"""Run a scenario, and compare adaptive control with the fixed-timer baseline on identical demand.

Used by the CLI now and by the M3 API (AnalyticsService), so results come from one place.
"""

from __future__ import annotations

import dataclasses
import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from synchro.config import Settings
from synchro.control.controller_factory import ControllerFactory
from synchro.domain.enums import ControlMode, RunSpeed
from synchro.domain.incidents import IncidentSpec
from synchro.domain.network_spec import load_network
from synchro.domain.value_objects import ComparisonResult, RunSummary, ScenarioSpec
from synchro.domain.weather import WeatherPeriod
from synchro.ids import RunId
from synchro.runtime.simulation_runner import RunRequest, SimulationRunner
from synchro.sim.demand_generator import DemandGenerator
from synchro.sim.sumo_traci_adapter import SumoTraciAdapter

log = logging.getLogger(__name__)


def run_once(
    settings: Settings,
    scenario: ScenarioSpec,
    mode: ControlMode,
    run_id: RunId,
    routes: Path,
    speed: RunSpeed = RunSpeed.MAX,
    gui: bool = False,
    incidents: Sequence[IncidentSpec] = (),
    weather: Sequence[WeatherPeriod] = (),
) -> RunSummary:
    """Run one scenario with one controller and return its summary."""
    network = load_network(settings.networks_dir, scenario.network)
    runner = SimulationRunner(
        RunRequest(
            run_id,
            scenario,
            mode,
            speed=speed,
            gui=gui,
            incidents=tuple(incidents),
            weather=tuple(weather),
        ),
        network,
        [routes],
        SumoTraciAdapter(settings),
        ControllerFactory.from_settings(settings),
        settings.timing,
        preempt_distance_m=settings.preempt_distance_m,
        log_dir=settings.runs_dir / network.name / "logs" / f"run{run_id}-{mode.value.lower()}",
    )
    summary = runner.execute()
    if mode is ControlMode.ADAPTIVE:
        for junction in network.junctions:
            scores = runner.scores_of(junction.tls_id)
            log.debug("%s final phase scores %s", junction.tls_id, dict(scores))
    return summary


@dataclass(frozen=True, slots=True)
class ComparisonRecord:
    """Both summaries of one scenario and the percentage changes."""

    scenario: ScenarioSpec
    fixed: RunSummary
    adaptive: RunSummary

    @property
    def result(self) -> ComparisonResult:
        """(adaptive - fixed) / fixed for the four headline metrics."""
        return ComparisonResult.of(self.adaptive, self.fixed)

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready form. Deterministic: no timestamps, no paths."""
        result = self.result
        changes = {
            "waiting_time": result.waiting_time_change_pct,
            "queue": result.queue_change_pct,
            "max_queue": ComparisonResult.percent_change(
                self.adaptive.max_queue_length, self.fixed.max_queue_length
            ),
            "travel_time": result.travel_time_change_pct,
            "throughput": result.throughput_change_pct,
        }
        return {
            "network": self.scenario.network,
            "scenario": self.scenario.demand_type.value,
            "fixed": dataclasses.asdict(self.fixed),
            "adaptive": dataclasses.asdict(self.adaptive),
            # JSON has no infinity: a change from a zero baseline is reported as null
            "change_pct": {
                k: round(v, 2) if math.isfinite(v) else None for k, v in changes.items()
            },
        }


def compare_scenario(
    settings: Settings,
    scenario: ScenarioSpec,
    incidents: Sequence[IncidentSpec] = (),
    weather: Sequence[WeatherPeriod] = (),
) -> ComparisonRecord:
    """Fixed-timer first, then adaptive, on the same route file."""
    routes = DemandGenerator(settings).generate_routes(scenario)
    fixed = run_once(
        settings,
        scenario,
        ControlMode.FIXED_TIMER,
        RunId(1),
        routes,
        incidents=incidents,
        weather=weather,
    )
    adaptive = run_once(
        settings,
        scenario,
        ControlMode.ADAPTIVE,
        RunId(2),
        routes,
        incidents=incidents,
        weather=weather,
    )
    return ComparisonRecord(scenario, fixed, adaptive)
