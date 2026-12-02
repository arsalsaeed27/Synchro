"""DELETE /incidents/{id}: clear a live incident early."""

from __future__ import annotations

from fastapi import APIRouter, status

from synchro.api import schemas
from synchro.api.deps import Incidents
from synchro.api.presenters import errors
from synchro.security.role_checker import Operator

router = APIRouter(prefix="/incidents", tags=["incidents"])


@router.delete(
    "/{incident_id}",
    status_code=status.HTTP_202_ACCEPTED,
    responses=errors(401, 403, 404, 409),
    summary="Clear an incident",
)
def clear_incident(incident_id: int, _: Operator, incidents: Incidents) -> schemas.IncidentOut:
    """409 if its run is not running or the incident is already over."""
    return schemas.IncidentOut.model_validate(incidents.clear(incident_id))
