"""Network metadata written by the builders (``sumo/networks/<name>/network.json``).

Until the database exists (M3) these frozen objects stand in for the RoadNetwork / Junction /
Approach / Detector / SignalPlan / SignalPhase entities: they tell the simulator which detectors
belong to which approach and which SUMO phase indices make up each logical signal phase.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Literal

from synchro.errors import DomainValidationError, NotFoundError
from synchro.ids import EdgeId, TlsId

PEDESTRIAN_APPROACH: Final = "P"


@dataclass(frozen=True, slots=True)
class PhaseSpec:
    """One logical phase: its SUMO green/yellow/all-red indices and the approaches it serves."""

    name: str
    green_index: int
    yellow_index: int
    all_red_index: int
    approaches: tuple[str, ...]
    fixed_green_sec: int


@dataclass(frozen=True, slots=True)
class ApproachSpec:
    """A junction approach (vehicles: E2/E1 detectors; pedestrians: crossing + walking areas)."""

    id: str
    kind: Literal["vehicle", "pedestrian"]
    edge: EdgeId | None = None
    e2_detectors: tuple[str, ...] = ()
    e1_detectors: tuple[str, ...] = ()
    crossings: tuple[str, ...] = ()
    walkingareas: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class JunctionSpec:
    """A signalised junction and its signal plan."""

    tls_id: TlsId
    name: str
    phases: tuple[PhaseSpec, ...]
    approaches: tuple[ApproachSpec, ...]

    @property
    def phase_count(self) -> int:
        """Number of logical phases."""
        return len(self.phases)

    def phase_of_sumo_index(self, index: int) -> int:
        """Logical phase whose green, yellow or all-red has SUMO program index ``index``."""
        for p, phase in enumerate(self.phases):
            if index in (phase.green_index, phase.yellow_index, phase.all_red_index):
                return p
        raise DomainValidationError(f"{self.tls_id}: SUMO phase {index} is not in the plan")


@dataclass(frozen=True, slots=True)
class DemandRole:
    """A fringe edge where traffic enters (origin) or leaves (sink), and its preset role."""

    edge: EdgeId
    role: str
    node: str


@dataclass(frozen=True, slots=True)
class WagonStop:
    """A wagon busStop and the through route wagons take to serve it."""

    id: str
    edge: EdgeId
    route_from: EdgeId
    route_to: EdgeId


@dataclass(frozen=True, slots=True)
class SchoolWalk:
    """Where SCHOOL_DISMISSAL pedestrians walk: across the school crossing between two edges."""

    from_edge: EdgeId
    to_edge: EdgeId
    from_pos: float
    to_pos: float


@dataclass(frozen=True, slots=True)
class NetworkSpec:
    """A built network folder."""

    name: str
    title: str
    folder: Path
    net_file: Path
    sumocfg: Path
    vtypes_file: Path
    additional_files: tuple[Path, ...]
    junctions: tuple[JunctionSpec, ...]
    origins: tuple[DemandRole, ...]
    sinks: tuple[DemandRole, ...]
    wagon_stops: tuple[WagonStop, ...]
    school_walk: SchoolWalk | None

    def junction(self, tls_id: TlsId) -> JunctionSpec:
        """Look up a junction by its traffic-light id."""
        for j in self.junctions:
            if j.tls_id == tls_id:
                return j
        raise NotFoundError(f"Junction {tls_id!r} is not in network {self.name!r}")


def load_network(networks_dir: Path, name: str) -> NetworkSpec:
    """Read ``networks_dir/<name>/network.json``."""
    folder = networks_dir / name
    meta_path = folder / "network.json"
    if not meta_path.is_file():
        raise NotFoundError(
            f"Network {name!r} not found at {folder} (run: python -m synchro.cli build-networks)"
        )
    try:
        meta: dict[str, Any] = json.loads(meta_path.read_text(encoding="utf-8"))
        return _parse(folder, meta)
    except (KeyError, TypeError, ValueError) as e:
        raise DomainValidationError(f"Invalid network metadata {meta_path}: {e}") from e


def _parse(folder: Path, meta: dict[str, Any]) -> NetworkSpec:
    junctions = tuple(
        JunctionSpec(
            tls_id=TlsId(j["tls_id"]),
            name=j["name"],
            phases=tuple(
                PhaseSpec(
                    name=p["name"],
                    green_index=int(p["green"]),
                    yellow_index=int(p["yellow"]),
                    all_red_index=int(p["all_red"]),
                    approaches=tuple(p["approaches"]),
                    fixed_green_sec=int(p["fixed_green_sec"]),
                )
                for p in j["phases"]
            ),
            approaches=tuple(
                ApproachSpec(
                    id=a["id"],
                    kind=a["kind"],
                    edge=EdgeId(a["edge"]) if a.get("edge") else None,
                    e2_detectors=tuple(a.get("e2", ())),
                    e1_detectors=tuple(a.get("e1", ())),
                    crossings=tuple(a.get("crossings", ())),
                    walkingareas=tuple(a.get("walkingareas", ())),
                )
                for a in j["approaches"]
            ),
        )
        for j in meta["junctions"]
    )
    demand = meta["demand"]
    walk = demand.get("school_walk")
    return NetworkSpec(
        name=meta["name"],
        title=meta["title"],
        folder=folder,
        net_file=folder / meta["net_file"],
        sumocfg=folder / meta["sumocfg"],
        vtypes_file=(folder / meta["vtypes_file"]).resolve(),
        additional_files=tuple(folder / f for f in meta["additional_files"]),
        junctions=junctions,
        origins=tuple(
            DemandRole(EdgeId(o["edge"]), o["role"], o["node"]) for o in demand["origins"]
        ),
        sinks=tuple(DemandRole(EdgeId(s["edge"]), s["role"], s["node"]) for s in demand["sinks"]),
        wagon_stops=tuple(
            WagonStop(s["id"], EdgeId(s["edge"]), EdgeId(s["from"]), EdgeId(s["to"]))
            for s in demand["bus_stops"]
        ),
        school_walk=(
            SchoolWalk(
                EdgeId(walk["from"]),
                EdgeId(walk["to"]),
                float(walk["from_pos"]),
                float(walk["to_pos"]),
            )
            if walk
            else None
        ),
    )
