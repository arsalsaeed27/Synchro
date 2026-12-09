"""Shared machinery for the reproducible SUMO network builders.

A network is described in Python (``NetworkDesign``: nodes, edges, explicit lane connections, crossings,
bus stops, signal phase groups, demand roles). ``build_network`` turns it into a SUMO network folder:

1. plain XML (``plain/*.nod.xml``, ``*.edg.xml``, ``*.con.xml``) -> ``netconvert --lefthand true``
2. reads the controlled links of every traffic light from that net and writes our own tlLogic
   (green / yellow / all-red per phase group, permissive right turns) -> second netconvert pass
3. generates detectors (E2 over the last 80 m of every signal approach lane, E1 100 m upstream)
4. writes ``stops.add.xml``, ``<name>.sumocfg``, ``network.json`` (metadata for the simulator) and a README
5. loads the result in ``sumo`` for 60 s and fails on any error

Nothing in a network folder is edited by hand: re-running the builder reproduces it exactly.
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from links import EdgeInfo, signal_links, successors_and_predecessors, upstream_edges

DEFAULT_SPEED = 13.89  # 50 km/h
SCHOOL_SPEED = 8.33  # 30 km/h
LANE_WIDTH = 3.2
YELLOW_SEC = 3
ALL_RED_SEC = 2
FIXED_GREEN_SEC = 40
E2_LENGTH_M = 80.0
E1_DISTANCE_M = 100.0
MIN_E2_PIECE_M = 5.0
DETECTOR_PERIOD_S = 3600
PEDESTRIAN_APPROACH = "P"
RIGHT_TURN_DIRS = frozenset({"r", "R", "t", "T"})  # left-hand traffic: right turns cross traffic
LEFT_TURN_DIRS = {"l", "L"}
TURN_NAMES = ("straight", "left", "right", "u_turn")
MOVEMENT_OF_DIR = {"s": "straight", "l": "left", "L": "left", "r": "right", "R": "right",
                   "t": "u_turn", "T": "u_turn"}  # fmt: skip


# ----------------------------------------------------------------------------------------- design
@dataclass(frozen=True)
class Node:
    """A plain-XML node."""

    id: str
    x: float
    y: float
    type: str = "priority"


@dataclass(frozen=True)
class Edge:
    """A plain-XML edge. ``lanes`` counts road lanes; a sidewalk (if any) is added as lane 0."""

    id: str
    src: str
    dst: str
    lanes: int
    speed: float = DEFAULT_SPEED
    priority: int = 2
    shape: tuple[tuple[float, float], ...] = ()
    sidewalk: bool = False
    name: str = ""

    def lane(self, road_lane: int) -> int:
        """SUMO lane index of a road lane (shifted by one when lane 0 is a sidewalk)."""
        return road_lane + 1 if self.sidewalk else road_lane


@dataclass(frozen=True)
class Conn:
    """Explicit connection between road lanes (indices exclude sidewalks)."""

    src: str
    dst: str
    from_lane: int
    to_lane: int


@dataclass(frozen=True)
class PhaseGroup:
    """One signal phase: the approaches (compass letters, or "P" for the crossing) that get green."""

    name: str
    approaches: tuple[str, ...]
    fixed_green_sec: int = FIXED_GREEN_SEC


@dataclass(frozen=True)
class Signal:
    """A signalised node and its phase groups (in program order)."""

    tls_id: str
    name: str
    phases: tuple[PhaseGroup, ...]


@dataclass(frozen=True)
class BusStop:
    """A busStop on a road lane (index excludes sidewalks)."""

    id: str
    edge: str
    road_lane: int
    start: float
    end: float
    name: str
    route_from: str  # wagons serving this stop enter here ...
    route_to: str  # ... and leave here


@dataclass(frozen=True)
class Place:
    """An office or school beside a road, with the stop in front of it.

    ``edge`` is the carriageway it stands on (people are dropped there); ``depart_edge`` is where
    traffic leaving it joins the network (the other direction of the same road).
    """

    id: str
    name: str
    kind: str  # "office" or "school"
    edge: str
    depart_edge: str
    start: float
    end: float
    side: str
    permanent: int = 2  # cars that never leave
    day: int = 4  # cars parked for the working or school day


@dataclass(frozen=True)
class DemandRole:
    """A fringe edge where vehicles enter (origin) or leave (sink) and its role in the demand presets.

    Origin roles: ``main_eb`` (travels east), ``main_wb`` (travels west), ``side``, ``school``.
    Sink roles: ``main_e``, ``main_w``, ``side``.
    """

    edge: str
    role: str


@dataclass(frozen=True)
class NetworkDesign:
    """Everything a builder needs to produce one network folder."""

    name: str
    title: str
    nodes: tuple[Node, ...]
    edges: tuple[Edge, ...]
    connections: tuple[Conn, ...]
    signals: tuple[Signal, ...]
    origins: tuple[DemandRole, ...]
    sinks: tuple[DemandRole, ...]
    crossings: tuple[tuple[str, tuple[str, ...]], ...] = ()  # (node, edges crossed)
    bus_stops: tuple[BusStop, ...] = ()
    school_walk: tuple[str, str] | None = None  # (edge, edge) pedestrians walk between
    side_demand_scale: float = 1.0  # multiplies the preset's side-road rate for this network
    one_way: tuple[str, ...] = ()  # one-way streets (for the 3D view)
    demand_scale: float = 1.0  # multiplies every preset arrival rate for this network
    # give-way vehicles wait at the stop line, never at a waiting point inside the junction
    wait_at_stop_line: bool = False
    never_teleport: bool = False  # stuck vehicles wait instead of being moved by SUMO
    free_left: bool = False  # kerb-lane left turns ignore the signal and only yield
    turn_shares: tuple[float, float, float, float] | None = None  # straight, left, right, U
    places: tuple[Place, ...] = ()
    readme: str = ""
    features: tuple[str, ...] = field(default_factory=tuple)

    def edge(self, edge_id: str) -> Edge:
        """Look up an edge by id."""
        for e in self.edges:
            if e.id == edge_id:
                return e
        raise KeyError(edge_id)


# ------------------------------------------------------------------------------- SUMO execution
def sumo_bin(sumo_home: Path, name: str) -> Path:
    """Path of a SUMO executable."""
    exe = f"{name}.exe" if os.name == "nt" else name
    path = sumo_home / "bin" / exe
    if not path.is_file():
        raise FileNotFoundError(f"SUMO binary not found: {path}")
    return path


def run_tool(cmd: Sequence[str | Path], cwd: Path) -> str:
    """Run a SUMO tool (never through a shell); raise with its output on failure or any error line."""
    result = subprocess.run(
        [str(c) for c in cmd], cwd=cwd, capture_output=True, text=True, check=False
    )
    output = (result.stdout + result.stderr).strip()
    if result.returncode != 0 or "Error:" in output:
        raise RuntimeError(f"{Path(str(cmd[0])).name} failed:\n{output}")
    return output


def _fmt(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def _write_xml(root: ET.Element, path: Path) -> None:
    ET.indent(root, space="    ")
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n",
        encoding="utf-8",
        newline="\n",
    )


# -------------------------------------------------------------------------------- plain XML
def write_plain(design: NetworkDesign, plain_dir: Path) -> tuple[Path, Path, Path]:
    """Write nodes / edges / connections plain XML; return their paths."""
    plain_dir.mkdir(parents=True, exist_ok=True)

    nodes = ET.Element("nodes")
    for n in design.nodes:
        ET.SubElement(nodes, "node", id=n.id, x=_fmt(n.x), y=_fmt(n.y), type=n.type)

    edges = ET.Element("edges")
    for e in design.edges:
        attrs = {
            "id": e.id,
            "from": e.src,
            "to": e.dst,
            "numLanes": str(e.lanes + (1 if e.sidewalk else 0)),
            "speed": _fmt(e.speed),
            "priority": str(e.priority),
        }
        if e.shape:
            attrs["shape"] = " ".join(f"{_fmt(x)},{_fmt(y)}" for x, y in e.shape)
        if e.name:
            attrs["name"] = e.name
        if not e.sidewalk:
            # Road lanes allow pedestrians by default; without this every junction becomes one
            # big walking area and SUMO discards the crossing ("invalid pedestrian topology").
            attrs["disallow"] = "pedestrian"
        el = ET.SubElement(edges, "edge", attrs)
        if e.sidewalk:
            ET.SubElement(el, "lane", index="0", allow="pedestrian", width="2.0")
            for i in range(1, e.lanes + 1):
                ET.SubElement(el, "lane", index=str(i), disallow="pedestrian")

    cons = ET.Element("connections")
    for c in design.connections:
        src, dst = design.edge(c.src), design.edge(c.dst)
        ET.SubElement(
            cons,
            "connection",
            {
                "from": c.src,
                "to": c.dst,
                "fromLane": str(src.lane(c.from_lane)),
                "toLane": str(dst.lane(c.to_lane)),
                # contPos 0: no waiting point inside the junction for this movement
                **({"contPos": "0"} if design.wait_at_stop_line else {}),
            },
        )
    for node, crossed in design.crossings:
        ET.SubElement(cons, "crossing", node=node, edges=" ".join(crossed), width="4")

    paths = (
        plain_dir / f"{design.name}.nod.xml",
        plain_dir / f"{design.name}.edg.xml",
        plain_dir / f"{design.name}.con.xml",
    )
    for root, path in zip((nodes, edges, cons), paths, strict=True):
        _write_xml(root, path)
    return paths


NETCONVERT_OPTIONS: tuple[str, ...] = (
    "--lefthand", "true",
    "--no-turnarounds", "true",
    "--tls.default-type", "static",
    "--junctions.corner-detail", "5",
    "--default.lanewidth", str(LANE_WIDTH),
    "--output.street-names", "true",
    "--no-warnings", "false",
)  # fmt: skip


# ------------------------------------------------------------------------------- net parsing
@dataclass(frozen=True)
class NetLane:
    """A lane as read from a built .net.xml."""

    id: str
    edge: str
    index: int
    length: float
    passenger: bool
    speed: float = DEFAULT_SPEED


@dataclass(frozen=True)
class NetConn:
    """A connection as read from a built .net.xml."""

    src: str
    dst: str
    from_lane: int
    to_lane: int
    direction: str
    tl: str
    link_index: int


@dataclass
class ParsedNet:
    """The parts of a .net.xml the builder needs."""

    junctions: dict[str, tuple[str, float, float]]  # id -> (type, x, y)
    edge_nodes: dict[str, tuple[str, str]]  # normal edge -> (from, to)
    lanes: dict[str, NetLane]
    edge_lanes: dict[str, list[NetLane]]
    connections: list[NetConn]
    crossings: dict[str, str]  # crossing edge id -> node id
    walkingareas: dict[str, list[str]]  # node id -> walkingarea edge ids


def parse_net(path: Path) -> ParsedNet:
    """Read junctions, lanes, connections, crossings and walking areas from a SUMO net."""
    root = ET.parse(path).getroot()
    junctions = {
        j.attrib["id"]: (j.attrib["type"], float(j.attrib["x"]), float(j.attrib["y"]))
        for j in root.iter("junction")
        if j.attrib.get("type") != "internal"
    }
    edge_nodes: dict[str, tuple[str, str]] = {}
    lanes: dict[str, NetLane] = {}
    edge_lanes: dict[str, list[NetLane]] = {}
    crossings: dict[str, str] = {}
    walkingareas: dict[str, list[str]] = {}
    for e in root.iter("edge"):
        eid, func = e.attrib["id"], e.attrib.get("function", "")
        if func == "crossing":
            crossings[eid] = eid[1:].rsplit("_", 1)[0]
            continue
        if func == "walkingarea":
            walkingareas.setdefault(eid[1:].rsplit("_", 1)[0], []).append(eid)
            continue
        if func:
            continue
        edge_nodes[eid] = (e.attrib["from"], e.attrib["to"])
        for ln in e.iter("lane"):
            allow, disallow = ln.attrib.get("allow"), ln.attrib.get("disallow")
            if allow is not None:
                passenger = "passenger" in allow.split()
            else:
                passenger = disallow is None or (
                    "passenger" not in disallow.split() and disallow != "all"
                )
            lane = NetLane(
                ln.attrib["id"],
                eid,
                int(ln.attrib["index"]),
                float(ln.attrib["length"]),
                passenger,
                float(ln.attrib["speed"]),
            )
            lanes[lane.id] = lane
            edge_lanes.setdefault(eid, []).append(lane)
    connections = [
        NetConn(
            c.attrib["from"],
            c.attrib["to"],
            int(c.attrib["fromLane"]),
            int(c.attrib["toLane"]),
            c.attrib.get("dir", ""),
            c.attrib.get("tl", ""),
            int(c.attrib.get("linkIndex", "-1")),
        )
        for c in root.iter("connection")
    ]
    return ParsedNet(junctions, edge_nodes, lanes, edge_lanes, connections, crossings, walkingareas)


def compass(net: ParsedNet, edge_id: str, node_id: str) -> str:
    """Compass side (N/E/S/W) from which ``edge_id`` arrives at ``node_id``."""
    _, jx, jy = net.junctions[node_id]
    src = net.edge_nodes[edge_id][0]
    _, sx, sy = net.junctions[src]
    angle = math.degrees(math.atan2(sy - jy, sx - jx)) % 360
    return "ENWS"[int(((angle + 45) % 360) // 90)]


def approach_edges(net: ParsedNet, tls_id: str) -> dict[str, str]:
    """Incoming road edges of a signal, keyed by compass side."""
    result: dict[str, str] = {}
    for c in net.connections:
        if c.tl == tls_id and c.src in net.edge_nodes:
            side = compass(net, c.src, tls_id)
            if result.setdefault(side, c.src) != c.src:
                raise ValueError(f"{tls_id}: two approach edges from side {side}")
    return result


# ------------------------------------------------------------------------------ signal program
def signal_program(
    net: ParsedNet,
    signal: Signal,
    free_left: bool = False,
    crossed: frozenset[str] = frozenset(),
) -> tuple[ET.Element, list[dict[str, object]], list[str]]:
    """Build our tlLogic, the phase metadata and the approach behind each signal link index."""
    links: dict[int, str] = {}  # link index -> approach id ("P" for the crossing)
    rights: set[int] = set()
    targets: dict[int, str] = {}  # vehicle link index -> target lane id
    lefts: set[int] = set()  # kerb-lane left turns that never face a red
    for c in net.connections:
        if c.tl != signal.tls_id or c.link_index < 0:
            continue
        if c.src in net.edge_nodes:
            links[c.link_index] = compass(net, c.src, signal.tls_id)
            targets[c.link_index] = f"{c.dst}_{c.to_lane}"
            if c.direction in RIGHT_TURN_DIRS:
                rights.add(c.link_index)
            kerb = min(ln.index for ln in net.edge_lanes[c.src] if ln.passenger)
            # a left turn that crosses a pedestrian crossing must obey the signal: it may not
            # run while people walk
            if (
                free_left
                and c.direction in LEFT_TURN_DIRS
                and c.from_lane == kerb
                and c.src not in crossed
                and c.dst not in crossed
            ):
                lefts.add(c.link_index)
        elif c.src in net.crossings or c.dst in net.crossings:
            links[c.link_index] = PEDESTRIAN_APPROACH
    size = max(links) + 1
    if sorted(links) != list(range(size)):
        raise ValueError(f"{signal.tls_id}: link indices are not contiguous")
    served = {a for group in signal.phases for a in group.approaches}
    missing = set(links.values()) - served
    if missing:
        raise ValueError(f"{signal.tls_id}: approaches {sorted(missing)} never get green")
    unknown = served - set(links.values())
    if unknown:
        raise ValueError(f"{signal.tls_id}: phase groups name unknown approaches {sorted(unknown)}")

    logic = ET.Element("tlLogic", id=signal.tls_id, type="static", programID="0", offset="0")
    phases_meta: list[dict[str, object]] = []
    index = 0
    for group in signal.phases:
        green = _green_state(links, rights | lefts, targets, group.approaches, size)
        yellow = "".join(
            "y" if green[i] in "Gg" and links[i] != PEDESTRIAN_APPROACH else "r"
            for i in range(size)
        )
        all_red = "r" * size
        # SUMO 'g' = go but give way: exactly the free left turn, in every phase of the cycle
        green, yellow, all_red = (_with_free(s, lefts) for s in (green, yellow, all_red))
        for duration, state, suffix in (
            (group.fixed_green_sec, green, ""),
            (YELLOW_SEC, yellow, " yellow"),
            (ALL_RED_SEC, all_red, " all-red"),
        ):
            ET.SubElement(
                logic,
                "phase",
                duration=str(duration),
                state=state,
                name=f"{group.name}{suffix}",
            )
        phases_meta.append(
            {
                "name": group.name,
                "green": index,
                "yellow": index + 1,
                "all_red": index + 2,
                "approaches": list(group.approaches),
                "fixed_green_sec": group.fixed_green_sec,
            }
        )
        index += 3
    return logic, phases_meta, [links[i] for i in range(size)]


def _with_free(state: str, free: set[int]) -> str:
    """``state`` with every link in ``free`` showing permissive green."""
    return "".join("g" if i in free else c for i, c in enumerate(state))


def _green_state(
    links: dict[int, str],
    rights: set[int],
    targets: dict[int, str],
    approaches: tuple[str, ...],
    size: int,
) -> str:
    """Green state string: protected 'G', permissive 'g' for right turns and lane merges.

    When several green links feed the same target lane only the first keeps 'G'; the others must
    yield ('g'), otherwise SUMO reports an unsafe green phase.
    """
    state: list[str] = []
    claimed: set[str] = set()
    for i in range(size):
        if links[i] not in approaches:
            state.append("r")
            continue
        target = targets.get(i)
        protected = i not in rights and (target is None or target not in claimed)
        if target is not None and protected:
            claimed.add(target)
        state.append("G" if protected else "g")
    return "".join(state)


# ---------------------------------------------------------------------------------- detectors
def _predecessors(net: ParsedNet, lane: NetLane) -> list[NetLane]:
    """Upstream road lanes feeding ``lane`` through a non-signalised node."""
    from_node = net.edge_nodes[lane.edge][0]
    if net.junctions[from_node][0].startswith("traffic_light"):
        return []
    preds = []
    for c in net.connections:
        if c.dst == lane.edge and c.to_lane == lane.index and c.src in net.edge_nodes:
            pred = net.lanes[f"{c.src}_{c.from_lane}"]
            if pred.passenger:
                preds.append(pred)
    return preds


def approach_detectors(
    net: ParsedNet, tls_id: str, side: str, edge_id: str
) -> tuple[list[ET.Element], list[str], list[str]]:
    """E2 detectors covering the last 80 m and E1 loops 100 m upstream of every approach lane."""
    elements: list[ET.Element] = []
    e2_ids: list[str] = []
    e1_ids: list[str] = []
    start = [ln for ln in net.edge_lanes[edge_id] if ln.passenger]

    seen: set[str] = set()
    frontier: list[tuple[NetLane, float]] = [(ln, E2_LENGTH_M) for ln in start]
    while frontier:
        lane, remaining = frontier.pop(0)
        if lane.id in seen:
            continue
        seen.add(lane.id)
        cover = min(remaining, lane.length)
        if cover < MIN_E2_PIECE_M:
            continue
        det_id = f"e2_{tls_id}_{side}_{lane.id}"
        elements.append(
            ET.Element(
                "laneAreaDetector",
                id=det_id,
                lane=lane.id,
                pos=_fmt(lane.length - cover),
                length=_fmt(cover),
                period=str(DETECTOR_PERIOD_S),
                file="NUL",
            )
        )
        e2_ids.append(det_id)
        if remaining > lane.length:
            frontier += [(p, remaining - lane.length) for p in _predecessors(net, lane)]

    seen.clear()
    frontier = [(ln, E1_DISTANCE_M) for ln in start]
    while frontier:
        lane, remaining = frontier.pop(0)
        if lane.id in seen:
            continue
        seen.add(lane.id)
        preds = _predecessors(net, lane) if remaining > lane.length else []
        if remaining <= lane.length or not preds:
            det_id = f"e1_{tls_id}_{side}_{lane.id}"
            pos = max(1.0, lane.length - remaining)
            elements.append(
                ET.Element(
                    "inductionLoop",
                    id=det_id,
                    lane=lane.id,
                    pos=_fmt(pos),
                    period=str(DETECTOR_PERIOD_S),
                    file="NUL",
                )
            )
            e1_ids.append(det_id)
        else:
            frontier += [(p, remaining - lane.length) for p in preds]
    return elements, e2_ids, e1_ids


# ------------------------------------------------------------------------------------- build
def build_network(design: NetworkDesign, out_root: Path, sumo_home: Path) -> Path:
    """Build ``out_root/<design.name>/`` from scratch and verify it loads in SUMO."""
    out_dir = out_root / design.name
    plain_dir = out_dir / "plain"
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*"):
        if old.is_file():
            old.unlink()
    nod, edg, con = write_plain(design, plain_dir)
    netconvert = sumo_bin(sumo_home, "netconvert")

    options = NETCONVERT_OPTIONS
    pass1 = plain_dir / f"{design.name}.pass1.net.xml"
    pass1_log = run_tool(
        [netconvert, "--node-files", nod, "--edge-files", edg, "--connection-files", con,
         *options, "--output-file", pass1],
        cwd=out_dir,
    )  # fmt: skip
    if "Warning" in pass1_log:
        raise RuntimeError(f"netconvert warnings for {design.name}:\n{pass1_log}")
    net1 = parse_net(pass1)

    tll_root = ET.Element("tlLogics")
    signals_meta: dict[str, list[dict[str, object]]] = {}
    link_order: dict[str, list[str]] = {}
    for signal in design.signals:
        if net1.junctions.get(signal.tls_id, ("",))[0] != "traffic_light":
            raise ValueError(f"{signal.tls_id} is not a traffic_light node")
        logic, phases, order = signal_program(
            net1,
            signal,
            design.free_left,
            frozenset(e for node, edges in design.crossings if node == signal.tls_id for e in edges),
        )
        tll_root.append(logic)
        signals_meta[signal.tls_id] = phases
        link_order[signal.tls_id] = order
    tll = plain_dir / f"{design.name}.tll.xml"
    _write_xml(tll_root, tll)

    net_file = out_dir / f"{design.name}.net.xml"
    netconvert_log = run_tool(
        [netconvert, "--node-files", nod, "--edge-files", edg, "--connection-files", con,
         "--tllogic-files", tll, *options, "--output-file", net_file],
        cwd=out_dir,
    )  # fmt: skip
    pass1.unlink()
    net = parse_net(net_file)
    if [(c.src, c.dst, c.tl, c.link_index) for c in net.connections] != [
        (c.src, c.dst, c.tl, c.link_index) for c in net1.connections
    ]:
        raise RuntimeError("link indices changed between netconvert passes")
    _strip_header(net_file)

    # signal-to-signal links
    edge_info = {
        eid: EdgeInfo(
            src,
            dst,
            max(ln.length for ln in net.edge_lanes[eid] if ln.passenger),
            max(ln.speed for ln in net.edge_lanes[eid] if ln.passenger),
            sum(1 for ln in net.edge_lanes[eid] if ln.passenger),
        )
        for eid, (src, dst) in net.edge_nodes.items()
        if any(ln.passenger for ln in net.edge_lanes[eid])
    }
    succ, pred = successors_and_predecessors(((c.src, c.dst) for c in net.connections), edge_info)
    approach_map = {
        (signal.tls_id, side): edge_id
        for signal in design.signals
        for side, edge_id in approach_edges(net, signal.tls_id).items()
    }
    signal_ids = {s.tls_id for s in design.signals}
    links_meta = signal_links(edge_info, succ, pred, approach_map)

    # detectors + junction metadata
    det_root = ET.Element("additional")
    junctions_meta: list[dict[str, object]] = []
    for signal in design.signals:
        approaches_meta: list[dict[str, object]] = []
        for side, edge_id in sorted(approach_edges(net, signal.tls_id).items()):
            elements, e2, e1 = approach_detectors(net, signal.tls_id, side, edge_id)
            det_root.extend(elements)
            approaches_meta.append(
                {
                    "id": side,
                    "kind": "vehicle",
                    "edge": edge_id,
                    "e2": e2,
                    "e1": e1,
                    "upstream_edges": upstream_edges(edge_id, edge_info, pred, signal_ids),
                    **_fed_links(net, signal.tls_id, edge_id, links_meta),
                }
            )
        crossings = [c for c, node in net.crossings.items() if node == signal.tls_id]
        if crossings:
            approaches_meta.append(
                {
                    "id": PEDESTRIAN_APPROACH,
                    "kind": "pedestrian",
                    "crossings": crossings,
                    "walkingareas": sorted(net.walkingareas.get(signal.tls_id, [])),
                }
            )
        junctions_meta.append(
            {
                "tls_id": signal.tls_id,
                "name": signal.name,
                "phases": signals_meta[signal.tls_id],
                "approaches": approaches_meta,
                "signal_links": link_order[signal.tls_id],
            }
        )
    detectors = out_dir / "detectors.add.xml"
    _write_xml(det_root, detectors)

    additional = ["detectors.add.xml"]
    if design.bus_stops or design.places:
        stops_root = ET.Element("additional")
        for s in design.bus_stops:
            lane = design.edge(s.edge).lane(s.road_lane)
            ET.SubElement(
                stops_root,
                "busStop",
                id=s.id,
                lane=f"{s.edge}_{lane}",
                startPos=_fmt(s.start),
                endPos=_fmt(s.end),
                name=s.name,
                lines="wagon",
            )
        for p in design.places:
            # a car park beside the kerb: parked cars leave the lane, then rejoin it
            lane_id = f"{p.edge}_{design.edge(p.edge).lane(0)}"
            area = ET.SubElement(
                stops_root,
                "parkingArea",
                id=p.id,
                lane=lane_id,
                startPos=_fmt(p.start),
                endPos=_fmt(p.end),
                name=p.name,
                roadsideCapacity="0",
            )
            for x, y, angle in _parking_spaces(net_file, lane_id, p.start):
                ET.SubElement(area, "space", x=_fmt(x), y=_fmt(y), angle=_fmt(angle))
        _write_xml(stops_root, out_dir / "stops.add.xml")
        additional.append("stops.add.xml")

    _write_sumocfg(design, out_dir, additional)
    meta = {
        "name": design.name,
        "title": design.title,
        "net_file": net_file.name,
        "sumocfg": f"{design.name}.sumocfg",
        "additional_files": additional,
        "vtypes_file": "../common/vtypes.add.xml",
        "junctions": junctions_meta,
        "links": links_meta,
        "edges": sorted(edge_info),
        "one_way": list(design.one_way),
        "demand": {
            "origins": [
                {"edge": o.edge, "role": o.role, "node": net.edge_nodes[o.edge][0]}
                for o in design.origins
            ],
            "sinks": [
                {"edge": s.edge, "role": s.role, "node": net.edge_nodes[s.edge][1]}
                for s in design.sinks
            ],
            "bus_stops": [
                {"id": s.id, "edge": s.edge, "from": s.route_from, "to": s.route_to}
                for s in design.bus_stops
            ],
            "school_walk": _school_walk(net, design.school_walk),
            "side_scale": design.side_demand_scale,
            **({"scale": design.demand_scale} if design.demand_scale != 1.0 else {}),
            **_places_meta(design),
            **_turn_plan(net, design),
        },
    }
    (out_dir / "network.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    _write_readme(design, out_dir, junctions_meta)
    verify_loads(out_dir / f"{design.name}.sumocfg", sumo_home)
    if "Warning" in netconvert_log:
        raise RuntimeError(f"netconvert warnings for {design.name}:\n{netconvert_log}")
    return out_dir


def _fed_links(
    net: ParsedNet, tls_id: str, approach_edge: str, links: list[dict[str, Any]]
) -> dict[str, list[str]]:
    """Links an approach feeds: ``through_links`` by straight movements, ``turn_links`` by turns."""
    fed: dict[str, set[str]] = {"through_links": set(), "turn_links": set()}
    for c in net.connections:
        if c.src != approach_edge or c.tl != tls_id:
            continue
        key = "through_links" if c.direction == "s" else "turn_links"
        fed[key].update(
            link["id"] for link in links if link["from"] == tls_id and c.dst in link["entry_edges"]
        )
    return {k: sorted(v) for k, v in fed.items()}


def _turn_plan(net: ParsedNet, design: NetworkDesign) -> dict[str, object]:
    """Which movement leads from each edge to which, for seeded turn choice (opt-in)."""
    if design.turn_shares is None:
        return {}
    movements: dict[str, dict[str, str]] = {}
    for c in net.connections:
        if c.src in net.edge_nodes and c.dst in net.edge_nodes:
            movements.setdefault(c.src, {})[MOVEMENT_OF_DIR[c.direction]] = c.dst
    signals = {s.tls_id for s in design.signals}
    decisions = sorted(
        edge
        for edge, moves in movements.items()
        if len(moves) > 1 and (net.edge_nodes[edge][1] in signals or "u_turn" in moves)
    )
    return {
        "turns": {
            "shares": dict(zip(TURN_NAMES, design.turn_shares, strict=True)),
            "decision_edges": decisions,
            "movements": {e: dict(sorted(m.items())) for e, m in sorted(movements.items())},
        }
    }


def _parking_spaces(net_file: Path, lane_id: str, start: float) -> list[tuple[float, ...]]:
    """Two rows of six spaces beside the kerb (left of travel), parallel to the road."""
    lane = next(x for x in ET.parse(net_file).getroot().iter("lane") if x.get("id") == lane_id)
    points = [tuple(float(v) for v in p.split(",")[:2]) for p in lane.attrib["shape"].split()]
    (ax, ay), (bx, by) = points[0], points[1]
    length = math.hypot(bx - ax, by - ay)
    dx, dy = (bx - ax) / length, (by - ay) / length
    heading = math.degrees(math.atan2(dx, dy)) % 360
    spaces = []
    for row in (4.6, 7.4):  # metres from the lane centre
        for k in range(6):
            along = start + 3.0 + 5.5 * k
            spaces.append((ax + dx * along - dy * row, ay + dy * along + dx * row, heading))
    return spaces


def _places_meta(design: NetworkDesign) -> dict[str, object]:
    if not design.places:
        return {}
    return {
        "places": [
            {
                "id": p.id,
                "name": p.name,
                "type": p.kind,
                "edge": p.edge,
                "road": design.edge(p.edge).name,
                "side": p.side,
                "depart_edge": p.depart_edge,
                "start": p.start,
                "end": p.end,
                "permanent": p.permanent,
                "day": p.day,
            }
            for p in design.places
        ]
    }


def _school_walk(net: ParsedNet, walk: tuple[str, str] | None) -> dict[str, object] | None:
    """Pedestrian walk across the school crossing: start/end 25 m from the junction."""
    if walk is None:
        return None
    src, dst = walk
    src_len = net.edge_lanes[src][0].length
    return {
        "from": src,
        "to": dst,
        "from_pos": round(src_len - 25.0, 2),
        "to_pos": 25.0,
    }


def _strip_header(path: Path) -> None:
    """Remove SUMO's generated-on comment (timestamp + absolute paths) so rebuilds are identical."""
    text = path.read_text(encoding="utf-8")
    start = text.find("<!--")
    end = text.find("-->", start)
    if start != -1 and end != -1 and start < text.find("<net"):
        text = text[:start] + text[end + 3 :].lstrip("\n")
    path.write_text(text, encoding="utf-8", newline="\n")


def _write_sumocfg(design: NetworkDesign, out_dir: Path, additional: Iterable[str]) -> None:
    root = ET.Element("configuration")
    inp = ET.SubElement(root, "input")
    ET.SubElement(inp, "net-file", value=f"{design.name}.net.xml")
    ET.SubElement(
        inp,
        "additional-files",
        value=",".join(["../common/vtypes.add.xml", *additional]),
    )
    time = ET.SubElement(root, "time")
    ET.SubElement(time, "step-length", value="1")
    proc = ET.SubElement(root, "processing")
    ET.SubElement(proc, "time-to-teleport", value="-1" if design.never_teleport else "300")
    if design.never_teleport:
        # after 15 s a driver edges past a vehicle stuck inside a junction, or the town locks up
        ET.SubElement(proc, "ignore-junction-blocker", value="15")
        ET.SubElement(proc, "collision.check-junctions", value="true")
        ET.SubElement(proc, "collision.action", value="warn")
    ET.SubElement(proc, "waiting-time-memory", value="10000")
    report = ET.SubElement(root, "report")
    ET.SubElement(report, "no-step-log", value="true")
    _write_xml(root, out_dir / f"{design.name}.sumocfg")


def _write_readme(design: NetworkDesign, out_dir: Path, junctions: list[dict[str, object]]) -> None:
    lines = [
        f"# {design.name} — {design.title}",
        "",
        "Generated by `python -m synchro.cli build-networks` "
        f"(`sumo/build/{design.name}.py`). Do not edit by hand.",
        "",
        design.readme.strip(),
        "",
        "## Features",
        *[f"- {f}" for f in design.features],
        "",
        "## Signals",
    ]
    for j in junctions:
        phases = j["phases"]
        assert isinstance(phases, list)
        plan = ", ".join(
            f"{p['name']} ({p['fixed_green_sec']} s)" for p in phases if isinstance(p, dict)
        )
        lines.append(f"- `{j['tls_id']}` {j['name']}: {plan}; each + yellow 3 s + all-red 2 s")
    lines += [
        "",
        "## Files",
        f"- `{design.name}.net.xml` network (left-hand traffic), `plain/` its plain-XML source",
        "- `detectors.add.xml` E2 (last 80 m of each signal approach lane) + E1 (100 m upstream)",
        *(["- `stops.add.xml` wagon stops"] if design.bus_stops else []),
        f"- `{design.name}.sumocfg` network + vehicle types + detectors (no routes)",
        "- `network.json` metadata read by the simulator (phases, approaches, detectors, demand)",
        "",
        "## View in sumo-gui",
        "```powershell",
        f"sumo-gui -c sumo\\networks\\{design.name}\\{design.name}.sumocfg",
        "# with traffic: python -m synchro.cli run --network "
        f"{design.name} --scenario routine --mode fixed --seed 1 --gui",
        "```",
        "",
    ]
    (out_dir / "README.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")


def verify_loads(sumocfg: Path, sumo_home: Path) -> None:
    """Load the network in SUMO for 60 s; any error or warning fails the build."""
    output = run_tool(
        [sumo_bin(sumo_home, "sumo"), "-c", sumocfg, "--end", "60", "--duration-log.disable"],
        cwd=sumocfg.parent,
    )
    if "Warning" in output:
        raise RuntimeError(f"SUMO warnings when loading {sumocfg.name}:\n{output}")
