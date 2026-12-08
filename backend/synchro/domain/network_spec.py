"""Network metadata written by the builders (``sumo/networks/<name>/network.json``).

Until the database exists (M3) these frozen objects stand in for the RoadNetwork / Junction /
Approach / Detector / SignalPlan / SignalPhase entities: they tell the simulator which detectors
belong to which approach and which SUMO phase indices make up each logical signal phase.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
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
    upstream_edges: tuple[EdgeId, ...] = ()  # edges of this arm back to the previous signal
    through_links: tuple[str, ...] = ()  # links fed by straight-on movements
    turn_links: tuple[str, ...] = ()  # links fed by turning movements


@dataclass(frozen=True, slots=True)
class LinkEdge:
    """An edge of a signal-to-signal link."""

    id: EdgeId
    length: float
    to_stop: float  # metres from the END of this edge to the downstream stop line


@dataclass(frozen=True, slots=True)
class LinkSpec:
    """The road from one signal to the next (the RoadLink entity's simulation data)."""

    id: str
    from_tls: TlsId
    to_tls: TlsId
    to_approach: str
    edges: tuple[LinkEdge, ...]
    length_m: float
    free_flow_sec: float
    capacity_veh: int


@dataclass(frozen=True, slots=True)
class JunctionSpec:
    """A signalised junction and its signal plan."""

    tls_id: TlsId
    name: str
    phases: tuple[PhaseSpec, ...]
    approaches: tuple[ApproachSpec, ...]
    signal_links: tuple[str, ...] = ()  # approach id behind each SUMO signal link index

    def approach(self, approach_id: str) -> ApproachSpec:
        """Look up an approach by id."""
        for a in self.approaches:
            if a.id == approach_id:
                return a
        raise NotFoundError(f"{self.tls_id} has no approach {approach_id!r}")

    def phase_serving(self, approach_id: str) -> int:
        """First logical phase that gives ``approach_id`` green."""
        for p, phase in enumerate(self.phases):
            if approach_id in phase.approaches:
                return p
        raise NotFoundError(f"{self.tls_id}: no phase serves {approach_id!r}")

    @property
    def phase_count(self) -> int:
        """Number of logical phases."""
        return len(self.phases)

    @property
    def walk_phase(self) -> int | None:
        """Logical phase that serves the pedestrian crossing, if the junction has one."""
        for p, phase in enumerate(self.phases):
            if PEDESTRIAN_APPROACH in phase.approaches:
                return p
        return None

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
class PlaceSpec:
    """An office or school, and the stop in front of it."""

    id: str
    name: str
    type: Literal["office", "school"]
    edge: EdgeId
    road: str
    side: str
    depart_edge: EdgeId
    start: float
    end: float
    permanent: int = 0  # cars that stay parked throughout
    day: int = 0  # cars parked during the school or office day


@dataclass(frozen=True, slots=True)
class SchoolWalk:
    """Where SCHOOL_DISMISSAL pedestrians walk: across the school crossing between two edges."""

    from_edge: EdgeId
    to_edge: EdgeId
    from_pos: float
    to_pos: float


@dataclass(frozen=True, slots=True)
class TurnShares:
    """Share of vehicles taking each movement at a junction; the four sum to 1."""

    straight: float
    left: float
    right: float
    u_turn: float

    def __post_init__(self) -> None:
        values = (self.straight, self.left, self.right, self.u_turn)
        if any(v < 0 for v in values) or not math.isclose(sum(values), 1.0, abs_tol=1e-9):
            raise DomainValidationError(f"turn shares must be >= 0 and sum to 1, got {values}")

    def of(self, movement: str) -> float:
        """Share of one movement name (``straight``, ``left``, ``right``, ``u_turn``)."""
        return float(getattr(self, movement))


@dataclass(frozen=True, slots=True)
class TurnPlan:
    """What a network needs for seeded turn choice."""

    shares: TurnShares
    movements: Mapping[str, Mapping[str, str]]  # edge -> movement name -> next edge
    decision_edges: frozenset[str]  # edges at whose end a vehicle picks a movement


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
    side_demand_scale: float = 1.0
    links: tuple[LinkSpec, ...] = ()
    road_edges: frozenset[EdgeId] = frozenset()  # every road edge (incident targets)
    one_way: tuple[EdgeId, ...] = ()  # one-way streets
    turns: TurnPlan | None = None  # None: vehicles drive to a chosen destination
    places: tuple[PlaceSpec, ...] = ()  # offices and schools
    demand_scale: float = 1.0  # multiplies every arrival rate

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


def _turn_plan(data: dict[str, Any] | None) -> TurnPlan | None:
    if data is None:
        return None
    return TurnPlan(
        TurnShares(**data["shares"]), data["movements"], frozenset(data["decision_edges"])
    )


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
                    upstream_edges=tuple(EdgeId(e) for e in a.get("upstream_edges", ())),
                    through_links=tuple(a.get("through_links", ())),
                    turn_links=tuple(a.get("turn_links", ())),
                )
                for a in j["approaches"]
            ),
            signal_links=tuple(j.get("signal_links", ())),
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
        road_edges=frozenset(EdgeId(e) for e in meta.get("edges", ())),
        one_way=tuple(EdgeId(e) for e in meta.get("one_way", ())),
        side_demand_scale=float(demand.get("side_scale", 1.0)),
        links=tuple(
            LinkSpec(
                id=link["id"],
                from_tls=TlsId(link["from"]),
                to_tls=TlsId(link["to"]),
                to_approach=link["to_approach"],
                edges=tuple(
                    LinkEdge(EdgeId(e["id"]), float(e["length"]), float(e["to_stop"]))
                    for e in link["edges"]
                ),
                length_m=float(link["length_m"]),
                free_flow_sec=float(link["free_flow_sec"]),
                capacity_veh=int(link["capacity_veh"]),
            )
            for link in meta.get("links", ())
        ),
        turns=_turn_plan(demand.get("turns")),
        places=tuple(PlaceSpec(**p) for p in demand.get("places", ())),
        demand_scale=float(demand.get("scale", 1.0)),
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
