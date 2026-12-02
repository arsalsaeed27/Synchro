"""Results: compare a run with its counterpart, and export a comparison."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Response, status
from fastapi.responses import JSONResponse

from synchro.api import schemas
from synchro.api.deps import Analytics, Exporter
from synchro.api.presenters import comparison_out, errors
from synchro.security.role_checker import AnyRole
from synchro.services.analytics_service import BaselinePending

router = APIRouter(prefix="/results", tags=["results"])


@router.get(
    "/{run_id}/compare",
    response_model=schemas.ComparisonOut,
    responses={
        202: {"model": schemas.BaselinePendingOut, "description": "Counterpart run in progress"},
        **errors(401, 404, 409, 429),
    },
    summary="Adaptive versus fixed-timer",
)
def compare(run_id: int, user: AnyRole, analytics: Analytics) -> schemas.ComparisonOut | Response:
    """200 with the comparison, or 202 while the counterpart run (same scenario, same seed) is not
    finished. ADMIN and ANALYST start a missing counterpart; a VIEWER gets 404."""
    result = analytics.compare(run_id, user.role, user.id)
    if isinstance(result, BaselinePending):
        pending = schemas.BaselinePendingOut(run_id=result.run_id, status=result.status)
        return JSONResponse(pending.model_dump(mode="json"), status_code=status.HTTP_202_ACCEPTED)
    return comparison_out(result)


@router.get(
    "/{comparison_id}/export",
    responses={
        200: {"content": {"text/csv": {}, "application/pdf": {}}},
        **errors(401, 404, 422),
    },
    response_class=Response,
    summary="Download a comparison",
)
def export(
    comparison_id: int,
    _: AnyRole,
    analytics: Analytics,
    exporter: Exporter,
    format: Literal["csv", "pdf"] = "csv",
) -> Response:
    """CSV (UTF-8) or a one-page PDF."""
    comparison = analytics.get_comparison(comparison_id)
    if format == "pdf":
        content, media = exporter.to_pdf(comparison), "application/pdf"
    else:
        content, media = exporter.to_csv(comparison), "text/csv; charset=utf-8"
    name = f"synchro-comparison-{comparison_id}.{format}"
    return Response(
        content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'}
    )
