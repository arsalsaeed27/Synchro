"""Scenario CRUD, including vehicle mix and scheduled incidents."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response, status

from synchro.api import schemas
from synchro.api.deps import Scenarios
from synchro.api.presenters import Limit, Offset, errors, scenario_out
from synchro.security.role_checker import AnyRole, Operator
from synchro.services.incident_rules import IncidentData
from synchro.services.scenario_service import ScenarioInput

router = APIRouter(prefix="/scenarios", tags=["scenarios"])


def _incident(body: schemas.IncidentIn) -> IncidentData:
    return IncidentData(**body.model_dump())


@router.get("", responses=errors(401, 422), summary="List scenarios")
def list_scenarios(
    _: AnyRole, scenarios: Scenarios, limit: Limit = 50, offset: Offset = 0
) -> schemas.Page[schemas.ScenarioOut]:
    """One page of scenarios."""
    page, total = scenarios.list(limit, offset)
    items = [scenario_out(s) for s in page]
    return schemas.Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/{scenario_id}", responses=errors(401, 404), summary="One scenario")
def get_scenario(scenario_id: int, _: AnyRole, scenarios: Scenarios) -> schemas.ScenarioOut:
    """A scenario with its scheduled incidents."""
    return scenario_out(scenarios.get(scenario_id))


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses=errors(401, 403, 409, 422),
    summary="Create a scenario",
)
def create_scenario(
    body: schemas.ScenarioCreate, user: Operator, scenarios: Scenarios
) -> schemas.ScenarioOut:
    """409 if two scheduled incidents change the same lane setting at the same time."""
    data = ScenarioInput(
        **body.model_dump(exclude={"incidents"}),
        incidents=tuple(_incident(i) for i in body.incidents),
    )
    return scenario_out(scenarios.create(data, user.id))


@router.patch(
    "/{scenario_id}",
    responses=errors(401, 403, 404, 409, 422),
    summary="Change a scenario that has not been run",
)
def update_scenario(
    scenario_id: int, body: schemas.ScenarioUpdate, _: Operator, scenarios: Scenarios
) -> schemas.ScenarioOut:
    """409 once the scenario has runs: their results must stay explainable."""
    changes: dict[str, Any] = {
        k: v for k, v in body.model_dump(exclude={"incidents"}).items() if v is not None
    }
    if body.incidents is not None:
        changes["incidents"] = tuple(_incident(i) for i in body.incidents)
    return scenario_out(scenarios.update(scenario_id, changes))


@router.delete(
    "/{scenario_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=errors(401, 403, 404, 409),
    summary="Delete a scenario",
)
def delete_scenario(scenario_id: int, _: Operator, scenarios: Scenarios) -> Response:
    """409 if the scenario has runs."""
    scenarios.delete(scenario_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
