"""ScenarioService: create, validate, change and delete scenarios and their scheduled incidents."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from synchro.config import Settings
from synchro.demand_profile import DEFAULT_START, minutes
from synchro.domain.entities import Incident, Scenario
from synchro.domain.enums import DemandType
from synchro.domain.value_objects import DEFAULT_VEHICLE_MIX, ScenarioSpec
from synchro.domain.weather import WeatherSetting
from synchro.errors import ConflictError, DomainValidationError
from synchro.repositories.entity_repositories import RunRepository, ScenarioRepository
from synchro.services.incident_rules import (
    IncidentData,
    check_no_overlap,
    resolve,
    validate_target,
    validate_timing,
)
from synchro.services.network_service import NetworkService
from synchro.sim.network_facts import network_facts

MAX_DURATION_SEC: Final = 7200
MAX_SEED: Final = 2**31 - 1


@dataclass(frozen=True, slots=True)
class ScenarioInput:
    """A complete scenario as requested."""

    name: str
    network_id: int
    demand_type: DemandType
    duration_sec: int
    random_seed: int
    coordination_enabled: bool = True
    vehicle_mix: Mapping[str, float] | None = None
    incidents: tuple[IncidentData, ...] = ()
    start_time: str = DEFAULT_START
    weather_setting: WeatherSetting = WeatherSetting.CLEAR


def duration_range(settings: Settings) -> tuple[int, int]:
    """Shortest allowed run: long enough for one maximal green; longest: two hours."""
    return settings.timing.max_green, MAX_DURATION_SEC


def incident_data(row: Incident) -> IncidentData:
    """The stored fields of an incident row."""
    return IncidentData(
        row.type,
        row.target_edge_id,
        row.start_at_sec,
        row.duration_sec,
        row.severity,
        row.lane_index,
    )


def incident_row(data: IncidentData) -> Incident:
    """A new, unowned row (set scenario_id or run_id before saving)."""
    return Incident(
        type=data.type,
        target_edge_id=data.target_edge_id,
        start_at_sec=data.start_at_sec,
        duration_sec=data.duration_sec,
        severity=data.severity if data.severity is not None else 1.0,
        lane_index=data.lane_index,
    )


class ScenarioService:
    """Business rules for scenarios; routers pass plain values, this layer decides."""

    def __init__(
        self,
        scenarios: ScenarioRepository,
        runs: RunRepository,
        networks: NetworkService,
        settings: Settings,
    ) -> None:
        self._scenarios = scenarios
        self._runs = runs
        self._networks = networks
        self._settings = settings

    def list(self, limit: int, offset: int) -> tuple[Sequence[Scenario], int]:
        """One page of scenarios and the total count."""
        return self._scenarios.list(limit=limit, offset=offset), self._scenarios.count()

    def get(self, scenario_id: int) -> Scenario:
        """A scenario (404 if unknown)."""
        return self._scenarios.require(scenario_id)

    def validate(self, data: ScenarioInput) -> tuple[ScenarioSpec, tuple[IncidentData, ...]]:
        """Check everything; returns the value object and the resolved incidents.

        SC: static typing vs runtime checking — mypy guarantees the TYPES of ``data`` at build
        time, but it cannot know whether network 7 exists, the mix sums to 1 or a lane is real;
        those are run-time checks on values (Java: compiler vs Bean Validation).
        """
        if not data.name.strip():
            raise DomainValidationError("name must not be blank")
        low, high = duration_range(self._settings)
        if not low <= data.duration_sec <= high:
            raise DomainValidationError(f"duration_sec must be {low} to {high}")
        if not 0 <= data.random_seed <= MAX_SEED:
            raise DomainValidationError(f"random_seed must be 0 to {MAX_SEED}")
        network = self._networks.simulation_spec(data.network_id)
        mix = dict(data.vehicle_mix if data.vehicle_mix is not None else DEFAULT_VEHICLE_MIX)
        spec = ScenarioSpec(  # validates the mix: known types, none negative, sum 1 ± 0.001
            name=data.name.strip(),
            network=network.name,
            demand_type=data.demand_type,
            duration_sec=data.duration_sec,
            random_seed=data.random_seed,
            vehicle_mix=mix,
            coordination_enabled=data.coordination_enabled,
            start_min=_start_minutes(data.start_time),
        )
        facts = network_facts(network.net_file)
        incidents: tuple[IncidentData, ...] = ()
        for raw in data.incidents:
            item = resolve(raw)
            validate_timing(item, data.duration_sec, self._settings.timing)
            validate_target(item, network, facts)
            check_no_overlap(item, incidents, facts)
            incidents = (*incidents, item)
        return spec, incidents

    def create(self, data: ScenarioInput, user_id: int | None) -> Scenario:
        """Validate and store a new scenario."""
        spec, incidents = self.validate(data)
        scenario = Scenario(
            name=spec.name,
            network_id=data.network_id,
            demand_type=spec.demand_type,
            duration_sec=spec.duration_sec,
            random_seed=spec.random_seed,
            coordination_enabled=spec.coordination_enabled,
            vehicle_mix=dict(spec.vehicle_mix),
            start_time=data.start_time,
            weather_setting=data.weather_setting,
            created_by_id=user_id,
            incidents=[incident_row(i) for i in incidents],
        )
        return self._scenarios.add(scenario)

    def update(self, scenario_id: int, changes: Mapping[str, object]) -> Scenario:
        """Change fields of a scenario that has never been run (409 afterwards).

        The result is validated as a whole, exactly like a new scenario.
        """
        scenario = self._scenarios.require(scenario_id)
        self._require_unused(scenario_id)
        current = ScenarioInput(
            name=scenario.name,
            network_id=scenario.network_id,
            demand_type=scenario.demand_type,
            duration_sec=scenario.duration_sec,
            random_seed=scenario.random_seed,
            coordination_enabled=scenario.coordination_enabled,
            vehicle_mix=scenario.vehicle_mix,
            incidents=tuple(incident_data(i) for i in scenario.incidents),
            start_time=scenario.start_time,
            weather_setting=scenario.weather_setting,
        )
        merged = ScenarioInput(**{**_fields(current), **changes})  # type: ignore[arg-type]
        spec, incidents = self.validate(merged)
        scenario.name = spec.name
        scenario.network_id = merged.network_id
        scenario.demand_type = spec.demand_type
        scenario.duration_sec = spec.duration_sec
        scenario.random_seed = spec.random_seed
        scenario.coordination_enabled = spec.coordination_enabled
        scenario.vehicle_mix = dict(spec.vehicle_mix)
        scenario.start_time = merged.start_time
        scenario.weather_setting = merged.weather_setting
        if "incidents" in changes:
            scenario.incidents = [incident_row(i) for i in incidents]
        self._scenarios.session.flush()
        self._scenarios.session.refresh(scenario)
        return scenario

    def delete(self, scenario_id: int) -> None:
        """Remove a scenario that has no runs (409 otherwise: the results would be lost)."""
        self._scenarios.require(scenario_id)
        self._require_unused(scenario_id)
        self._scenarios.delete(scenario_id)

    def _require_unused(self, scenario_id: int) -> None:
        if self._runs.has_runs(scenario_id):
            raise ConflictError(f"Scenario {scenario_id} has simulation runs and is kept for them")


def _start_minutes(clock: str) -> int:
    try:
        return minutes(clock)
    except ValueError as e:
        raise DomainValidationError(f"start_time must be HH:MM (24-hour), got {clock!r}") from e


def _fields(data: ScenarioInput) -> dict[str, object]:
    return {name: getattr(data, name) for name in ScenarioInput.__slots__}
