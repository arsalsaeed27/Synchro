"""Simulation runs: start, stop, control, history and live incidents."""

from __future__ import annotations

from fastapi import APIRouter, status

from synchro.api import schemas
from synchro.api.deps import Context, Incidents, Simulations
from synchro.api.presenters import Limit, Offset, errors, run_out
from synchro.domain.enums import RunStatus
from synchro.security.role_checker import AnyRole, Operator
from synchro.services.incident_rules import IncidentData

router = APIRouter(prefix="/runs", tags=["runs"])


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    responses=errors(401, 403, 404, 422, 429),
    summary="Start a run",
)
def start_run(
    body: schemas.RunCreate, user: Operator, simulations: Simulations
) -> schemas.RunAccepted:
    """The run is queued and a worker process starts it. 429 when all workers are busy."""
    run = simulations.start_run(
        body.scenario_id,
        body.mode,
        body.speed,
        user.id,
        auto_incidents=body.auto_incidents,
        weather=body.weather,
    )
    return schemas.RunAccepted(run_id=run.id, status=RunStatus.QUEUED)


@router.get("", responses=errors(401, 422), summary="Run history")
def list_runs(
    _: AnyRole,
    simulations: Simulations,
    limit: Limit = 50,
    offset: Offset = 0,
    scenario_id: int | None = None,
    run_status: RunStatus | None = None,
) -> schemas.Page[schemas.RunOut]:
    """Newest first; filter by scenario and status."""
    page, total = simulations.list(limit, offset, scenario_id, run_status)
    return schemas.Page(items=[run_out(r) for r in page], total=total, limit=limit, offset=offset)


@router.get("/options", responses=errors(401), summary="Launcher settings")
def run_options(_: AnyRole, context: Context) -> schemas.RunOptionsOut:
    """Declared before /{run_id}, so "options" is not read as a run id."""
    return schemas.RunOptionsOut(incidents_per_hour=context.settings.incidents_per_hour)


@router.get("/{run_id}", responses=errors(401, 404), summary="One run")
def get_run(run_id: int, _: AnyRole, simulations: Simulations) -> schemas.RunOut:
    """Status, progress and, once completed, the summary."""
    return run_out(simulations.get(run_id))


@router.patch(
    "/{run_id}", responses=errors(401, 403, 404, 409, 422), summary="Pause, resume or change speed"
)
def control_run(
    run_id: int, body: schemas.RunControl, _: Operator, simulations: Simulations
) -> schemas.RunOut:
    """409 if the run is not active."""
    return run_out(simulations.control(run_id, body.paused, body.speed))


@router.delete(
    "/{run_id}",
    status_code=status.HTTP_202_ACCEPTED,
    responses=errors(401, 403, 404, 409),
    summary="Stop a run",
)
def stop_run(run_id: int, _: Operator, simulations: Simulations) -> schemas.RunAccepted:
    """The worker stops at its next step; the run ends as FAILED, "stopped by user"."""
    run = simulations.stop_run(run_id)
    return schemas.RunAccepted(run_id=run.id, status=run.status)


@router.put(
    "/{run_id}/view",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=errors(401, 403, 404, 409, 422),
    summary="Where the camera is looking",
)
def look_at(run_id: int, body: schemas.CameraView, _: Operator, simulations: Simulations) -> None:
    """Live accidents are likelier in view."""
    simulations.look_at(run_id, body.x, body.y, body.radius)


@router.get("/{run_id}/decisions", responses=errors(401, 404, 422), summary="Decision log")
def list_decisions(
    run_id: int, _: AnyRole, simulations: Simulations, limit: Limit = 100, offset: Offset = 0
) -> schemas.Page[schemas.DecisionOut]:
    """Controller decisions with their reasons, oldest first."""
    page, total = simulations.decisions(run_id, limit, offset)
    items = [schemas.DecisionOut.model_validate(d) for d in page]
    return schemas.Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/{run_id}/metrics", responses=errors(401, 404, 422), summary="Metric samples")
def list_metrics(
    run_id: int, _: AnyRole, simulations: Simulations, limit: Limit = 500, offset: Offset = 0
) -> schemas.Page[schemas.MetricOut]:
    """Per-junction samples every 10 simulation seconds, oldest first."""
    page, total = simulations.metrics(run_id, limit, offset)
    items = [schemas.MetricOut.model_validate(m) for m in page]
    return schemas.Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/{run_id}/incidents", responses=errors(401, 404), summary="Incidents of a run")
def list_incidents(run_id: int, _: AnyRole, simulations: Simulations) -> list[schemas.IncidentOut]:
    """Scheduled and injected incidents with when they were applied and cleared."""
    return [schemas.IncidentOut.model_validate(i) for i in simulations.incidents(run_id)]


@router.post(
    "/{run_id}/incidents",
    status_code=status.HTTP_201_CREATED,
    responses=errors(401, 403, 404, 409, 422),
    summary="Inject an incident",
)
def inject_incident(
    run_id: int, body: schemas.IncidentIn, _: Operator, incidents: Incidents
) -> schemas.IncidentOut:
    """Applied at the next simulation step (``start_at_sec`` in the past means now).

    409 if the run is not RUNNING or the incident overlaps another on the same lane setting.
    """
    row = incidents.inject(run_id, IncidentData(**body.model_dump()))
    return schemas.IncidentOut.model_validate(row)
