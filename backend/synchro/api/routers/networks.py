"""Networks: list, detail, geometry, import."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile, status

from synchro.api import schemas
from synchro.api.deps import Networks
from synchro.api.presenters import Limit, Offset, errors, network_detail, network_out
from synchro.security.role_checker import Admin, AnyRole

router = APIRouter(prefix="/networks", tags=["networks"])


@router.get("", responses=errors(401, 422), summary="List networks")
def list_networks(
    _: AnyRole, networks: Networks, limit: Limit = 50, offset: Offset = 0
) -> schemas.Page[schemas.NetworkOut]:
    """Networks with junction names, centre and bounding box."""
    page, total = networks.list(limit, offset)
    items = [network_out(n, networks) for n in page]
    return schemas.Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/{network_id}", responses=errors(401, 404), summary="One network")
def get_network(network_id: int, _: AnyRole, networks: Networks) -> schemas.NetworkDetail:
    """Junctions, approaches, detectors, signal plans and road links."""
    return network_detail(networks.get(network_id), networks)


@router.get(
    "/{network_id}/geometry",
    responses=errors(401, 404),
    summary="Geometry for the 3D view",
)
def get_geometry(network_id: int, _: AnyRole, networks: Networks) -> schemas.Geometry:
    """Lanes, junctions, signal heads, stops and crossings in SUMO metres."""
    return schemas.Geometry.model_validate(networks.geometry(networks.get(network_id)))


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses=errors(401, 403, 422),
    summary="Import a network",
)
def import_network(
    _: Admin,
    networks: Networks,
    name: Annotated[str, Form(description="2-40 characters: a-z, 0-9, _")],
    net_file: Annotated[UploadFile, File(description=".net.xml built with --lefthand true")],
    poly_file: Annotated[UploadFile | None, File(description="optional .poly.xml")] = None,
) -> schemas.NetworkDetail:
    """Upload a SUMO network. Imported networks can be viewed but not simulated."""
    limit = 64 * 1024 * 1024  # never buffer more than this, whatever the configured limit is
    poly = poly_file.file.read(limit) if poly_file else None
    network = networks.import_network(name, net_file.file.read(limit), poly)
    return network_detail(network, networks)
