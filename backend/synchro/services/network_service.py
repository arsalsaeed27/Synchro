"""NetworkService: list, inspect, import networks and serve their geometry."""

from __future__ import annotations

import logging
import re
import shutil
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from synchro.config import Settings
from synchro.domain.entities import Approach, Junction, RoadNetwork, SignalPhase, SignalPlan
from synchro.domain.network_spec import NetworkSpec, load_network
from synchro.errors import DomainValidationError, NotFoundError, SynchroError
from synchro.repositories.entity_repositories import NetworkRepository
from synchro.services.network_records import LANE_CAPACITY_VPH
from synchro.sim.geometry import cached_geometry
from synchro.sim.network_facts import NetworkFacts

log = logging.getLogger(__name__)

NAME_PATTERN: Final = re.compile(r"^[a-z0-9][a-z0-9_]{1,39}$")


@dataclass(frozen=True, slots=True)
class NetworkLocation:
    """Where a network's files are, and its build metadata if it has any."""

    folder: Path
    net_file: Path
    spec: NetworkSpec | None
    poly_file: Path | None


class NetworkService:
    """Networks registered in the database, backed by files on disk."""

    def __init__(self, networks: NetworkRepository, settings: Settings) -> None:
        self._networks = networks
        self._settings = settings

    def list(self, limit: int, offset: int) -> tuple[Sequence[RoadNetwork], int]:
        """One page of networks and the total count."""
        return self._networks.list(limit=limit, offset=offset), self._networks.count()

    def get(self, network_id: int) -> RoadNetwork:
        """A network (NotFoundError → 404)."""
        return self._networks.require(network_id)

    def locate(self, network: RoadNetwork) -> NetworkLocation:
        """Files of a built network (networks_dir) or an imported one (imports_dir)."""
        if network.simulatable:
            spec = load_network(self._settings.networks_dir, network.name)
            return NetworkLocation(spec.folder, spec.net_file, spec, None)
        folder = self._settings.imports_dir / network.name
        net_file = folder / f"{network.name}.net.xml"
        if not net_file.is_file():
            raise NotFoundError(f"Files of network {network.name!r} are missing")
        return NetworkLocation(folder, net_file, None, folder / f"{network.name}.poly.xml")

    def geometry(self, network: RoadNetwork) -> dict[str, Any]:
        """The geometry payload (built on first request, then cached)."""
        where = self.locate(network)
        return cached_geometry(where.folder, where.net_file, where.spec, where.poly_file)

    def simulation_spec(self, network_id: int) -> NetworkSpec:
        """Metadata needed to simulate; unknown or view-only networks are invalid input (422)."""
        network = self._networks.get(network_id)
        if network is None:
            raise DomainValidationError(f"Unknown network {network_id}")
        spec = self.locate(network).spec
        if spec is None:
            raise DomainValidationError(
                f"Network {network.name!r} was imported: it can be viewed but not simulated"
            )
        return spec

    # -------------------------------------------------------------------------------- import
    def import_network(self, name: str, net: bytes, poly: bytes | None = None) -> RoadNetwork:
        """Register an uploaded .net.xml (view only). Every problem is a 422."""
        if not NAME_PATTERN.match(name):
            raise DomainValidationError("name must be 2-40 characters of a-z, 0-9 and _")
        if self._networks.find_by_name(name) is not None:
            raise DomainValidationError(f"A network called {name!r} already exists")
        self._check_xml(net, "net", "net file")
        if poly is not None:
            self._check_xml(poly, "additional", "polygon file")
        if b'lefthand="true"' not in net[:4000]:
            raise DomainValidationError("The network must be built with --lefthand true")

        folder = self._settings.imports_dir / name
        folder.mkdir(parents=True, exist_ok=True)
        net_file = folder / f"{name}.net.xml"
        try:
            net_file.write_bytes(net)
            if poly is not None:
                (folder / f"{name}.poly.xml").write_bytes(poly)
            facts = NetworkFacts(net_file)
            if not facts.signal_ids():
                raise DomainValidationError("The network has no signalised junction")
            network = self._networks.add(
                RoadNetwork(
                    name=name,
                    title="imported network",
                    net_file_path=f"{name}/{net_file.name}",
                    simulatable=False,
                    junctions=[self._imported_junction(facts, t) for t in facts.signal_ids()],
                )
            )
        except SynchroError:
            shutil.rmtree(folder, ignore_errors=True)  # leave nothing half-imported behind
            raise
        log.info("imported network %s with %d junctions", name, len(network.junctions))
        return network

    def _check_xml(self, data: bytes, root_tag: str, label: str) -> None:
        if len(data) > self._settings.max_upload_mb * 1024 * 1024:
            raise DomainValidationError(f"{label} is larger than {self._settings.max_upload_mb} MB")
        if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
            raise DomainValidationError(f"{label}: document type declarations are not accepted")
        try:
            root = ET.fromstring(data)
        except ET.ParseError as e:
            raise DomainValidationError(f"{label} is not well-formed XML: {e}") from e
        if root.tag != root_tag:
            raise DomainValidationError(f"{label}: expected a <{root_tag}> document")

    def _imported_junction(self, facts: NetworkFacts, tls_id: str) -> Junction:
        node = facts.net.getNode(tls_id) if facts.net.hasNode(tls_id) else None
        approaches = []
        for i, edge in enumerate(node.getIncoming() if node else ()):
            lanes = len(facts.car_lanes(edge.getID()))
            if lanes and not edge.getFunction():
                approaches.append(
                    Approach(direction=f"A{i}", lanes=lanes, capacity_vph=lanes * LANE_CAPACITY_VPH)
                )
        states = facts.signal_states(tls_id)
        limits = self._settings.timing
        phases = [
            SignalPhase(
                index=n,
                state_string=states[i],
                min_green_sec=limits.min_green,
                max_green_sec=limits.max_green,
            )
            for n, i in enumerate(facts.green_state_indices(tls_id))
        ]
        return Junction(
            sumo_tls_id=tls_id,
            name=tls_id,
            approaches=approaches,
            signal_plan=SignalPlan(cycle_length_sec=0, phases=phases),
        )
