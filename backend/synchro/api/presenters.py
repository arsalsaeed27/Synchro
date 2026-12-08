"""Build response DTOs from entities (the only place that knows both shapes)."""

from __future__ import annotations

from typing import Annotated, Any, Final

from fastapi import Query

from synchro.api import schemas
from synchro.domain.entities import RoadNetwork, Scenario, SimulationRun
from synchro.services.analytics_service import Comparison
from synchro.services.network_service import NetworkService

Limit = Annotated[int, Query(ge=1, le=500, description="page size")]
Offset = Annotated[int, Query(ge=0)]

_DESCRIPTIONS: Final = {
    401: "Missing or invalid token",
    403: "Role not allowed",
    404: "Not found",
    409: "Conflicts with the current state",
    422: "Invalid input",
    429: "Capacity or rate limit reached",
}


def errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    """OpenAPI documentation of the error responses of a route."""
    return {c: {"model": schemas.ErrorBody, "description": _DESCRIPTIONS[c]} for c in codes}


def network_out(network: RoadNetwork, service: NetworkService) -> schemas.NetworkOut:
    """A network card; bounds and centre come from its geometry."""
    min_x, min_y, max_x, max_y = service.geometry(network)["bounds"]
    return schemas.NetworkOut(
        id=network.id,
        name=network.name,
        title=network.title,
        simulatable=network.simulatable,
        junction_names=[j.name for j in sorted(network.junctions, key=lambda j: j.id)],
        center=[round((min_x + max_x) / 2, 2), round((min_y + max_y) / 2, 2)],
        bounds=[min_x, min_y, max_x, max_y],
    )


def network_detail(network: RoadNetwork, service: NetworkService) -> schemas.NetworkDetail:
    """A network with junctions and links."""
    return schemas.NetworkDetail(
        **network_out(network, service).model_dump(),
        junctions=[schemas.JunctionOut.model_validate(j) for j in network.junctions],
        road_links=[schemas.RoadLinkOut.model_validate(x) for x in network.road_links],
    )


def scenario_out(scenario: Scenario) -> schemas.ScenarioOut:
    """A scenario with its network's name and scheduled incidents."""
    return schemas.ScenarioOut(
        id=scenario.id,
        name=scenario.name,
        network_id=scenario.network_id,
        network_name=scenario.network.name,
        demand_type=scenario.demand_type,
        duration_sec=scenario.duration_sec,
        random_seed=scenario.random_seed,
        coordination_enabled=scenario.coordination_enabled,
        vehicle_mix=scenario.vehicle_mix,
        incidents=[schemas.IncidentOut.model_validate(i) for i in scenario.incidents],
        created_at=scenario.created_at,
    )


def run_out(run: SimulationRun) -> schemas.RunOut:
    """A run with its scenario's names and, if completed, its summary."""
    scenario = run.scenario
    return schemas.RunOut(
        id=run.id,
        scenario_id=run.scenario_id,
        scenario_name=scenario.name,
        network_id=scenario.network_id,
        network_name=scenario.network.name,
        control_mode=run.control_mode,
        status=run.status,
        speed=run.speed,
        paused=run.paused,
        auto_incidents=run.auto_incidents,
        weather=run.weather,
        sim_time_sec=run.sim_time_sec,
        duration_sec=scenario.duration_sec,
        error_message=run.error_message,
        created_at=run.created_at,
        started_at=run.started_at,
        ended_at=run.ended_at,
        summary=schemas.SummaryOut.model_validate(run.summary) if run.summary else None,
    )


def comparison_out(c: Comparison) -> schemas.ComparisonOut:
    """A comparison in the shape of ``compare --all --json``."""
    scenario = c.adaptive_run.scenario
    return schemas.ComparisonOut(
        comparison_id=c.row.id,
        scenario_id=scenario.id,
        network=scenario.network.name,
        scenario=scenario.demand_type,
        adaptive_run_id=c.adaptive_run.id,
        baseline_run_id=c.baseline_run.id,
        fixed=schemas.SummaryOut.model_validate(c.fixed),
        adaptive=schemas.SummaryOut.model_validate(c.adaptive),
        change_pct=schemas.ChangePct(**c.change_pct()),
        incidents_differ=c.incidents_differ,
        created_at=c.row.created_at,
    )
