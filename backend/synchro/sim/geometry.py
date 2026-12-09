"""Network geometry for the 3D view (FRONTEND.md "Geometry endpoint payload").

Everything is read from the compiled ``.net.xml`` with sumolib, so coordinates are SUMO metres
(x east, y north) with the same origin as the vehicle positions in the live stream. Angles are SUMO's:
degrees clockwise from north. Left-hand traffic is already part of the compiled lane shapes.
"""

from __future__ import annotations

import json
import math
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final

from synchro.domain.network_spec import NetworkSpec
from synchro.errors import DomainValidationError
from synchro.sim.network_facts import NetworkFacts, network_facts

GEOMETRY_FILE: Final = "geometry.json"
CROSSING_WIDTH: Final = 4.0
POLYGON_TYPES: Final = ("building", "park", "water", "parking")
Point = tuple[float, float]


def _points(shape: Sequence[Sequence[float]]) -> list[list[float]]:
    return [[round(float(p[0]), 2), round(float(p[1]), 2)] for p in shape]


def _heading(a: Sequence[float], b: Sequence[float]) -> float:
    """Degrees clockwise from north of the direction a → b."""
    return round(math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) % 360, 1)


def _mean(points: Sequence[Sequence[float]]) -> Point:
    n = len(points)
    return (sum(p[0] for p in points) / n, sum(p[1] for p in points) / n)


def _lanes(facts: NetworkFacts, one_way: set[str], school: set[str]) -> list[dict[str, Any]]:
    lanes = []
    for edge in facts.net.getEdges(withInternal=False):
        if edge.getFunction():
            continue
        for lane in edge.getLanes():
            lanes.append(
                {
                    "id": lane.getID(),
                    "edge": edge.getID(),
                    "shape": _points(lane.getShape()),
                    "width": round(float(lane.getWidth()), 2),
                    "allow": sorted(lane.getPermissions()),
                    "speed": round(float(lane.getSpeed()), 2),
                    "name": edge.getName() or None,
                    "one_way": edge.getID() in one_way,
                    "school_zone": edge.getID() in school,
                }
            )
    return lanes


def _edges(facts: NetworkFacts) -> list[dict[str, Any]]:
    """Each road's name and end nodes, so the views can say which junctions it lies between."""
    return [
        {
            "id": edge.getID(),
            "name": edge.getName() or None,
            "from_node": edge.getFromNode().getID(),
            "to_node": edge.getToNode().getID(),
        }
        for edge in facts.net.getEdges(withInternal=False)
        if not edge.getFunction()
    ]


def _junctions(facts: NetworkFacts, names: dict[str, str]) -> list[dict[str, Any]]:
    signals = set(facts.signal_ids())
    junctions = []
    for node in facts.net.getNodes():
        shape = node.getShape()
        if not shape:
            continue
        node_id = node.getID()
        junctions.append(
            {
                "id": node_id,
                "shape": _points(shape),
                "tls_id": node_id if node_id in signals else None,
                "name": names.get(node_id),
            }
        )
    return junctions


def _crossing_shapes(net_file: Path) -> dict[str, tuple[list[list[float]], float]]:
    """Shape and width of every crossing, keyed by crossing edge id."""
    crossings = {}
    for edge in ET.parse(net_file).getroot().iter("edge"):
        if edge.get("function") != "crossing":
            continue
        lane = edge.find("lane")
        assert lane is not None
        shape = [[float(v) for v in p.split(",")[:2]] for p in lane.get("shape", "").split()]
        crossings[edge.get("id", "")] = (_points(shape), float(lane.get("width", CROSSING_WIDTH)))
    return crossings


def _heads(
    facts: NetworkFacts, spec: NetworkSpec, crossings: dict[str, tuple[list[list[float]], float]]
) -> list[dict[str, Any]]:
    """Signal heads at the stop line of every approach, and the signal groups (phases)."""
    result = []
    for junction in spec.junctions:
        links: dict[str, list[int]] = {}
        for index, approach_id in enumerate(junction.signal_links):
            links.setdefault(approach_id, []).append(index)
        heads = []
        for approach in junction.approaches:
            if approach.kind == "vehicle" and approach.edge is not None:
                edge = facts.net.getEdge(approach.edge)
                ends = [edge.getLanes()[i].getShape()[-2:] for i in facts.car_lanes(approach.edge)]
                x, y = _mean([end[-1] for end in ends])
                angle = _heading(ends[0][0], ends[0][-1])
                heads.append((x, y, angle, approach.id))
            else:
                for crossing in approach.crossings:
                    shape = crossings[crossing][0]
                    heads.append(
                        (shape[0][0], shape[0][1], _heading(shape[0], shape[-1]), approach.id)
                    )
                    heads.append(
                        (shape[-1][0], shape[-1][1], _heading(shape[-1], shape[0]), approach.id)
                    )
        result.append(
            {
                "id": junction.tls_id,
                "name": junction.name,
                "heads": [
                    {
                        "x": round(float(x), 2),
                        "y": round(float(y), 2),
                        "angle": angle,
                        "approach": approach_id,
                        "link_indices": links.get(approach_id, []),
                    }
                    for x, y, angle, approach_id in heads
                ],
                # signal groups: the live stream's signals[tls].phase is one of these names
                "phases": [
                    {
                        "name": p.name,
                        "approaches": list(p.approaches),
                        "link_indices": sorted(i for a in p.approaches for i in links.get(a, [])),
                    }
                    for p in junction.phases
                ],
            }
        )
    return result


def _places(facts: NetworkFacts, spec: NetworkSpec) -> list[dict[str, Any]]:
    """Offices and schools with the point on the kerb lane in front of each."""
    result = []
    for place in spec.places:
        lanes = facts.net.getEdge(place.edge).getLanes()
        shape = lanes[facts.car_lanes(place.edge)[0]].getShape()
        (ax, ay), (bx, by) = shape[0][:2], shape[-1][:2]
        length = math.hypot(bx - ax, by - ay) or 1.0
        dx, dy = (bx - ax) / length, (by - ay) / length
        along = (place.start + place.end) / 2
        result.append(
            {
                "name": place.name,
                "type": place.type,
                "edge": place.edge,
                "road": place.road,
                "side": place.side,
                "x": round(ax + dx * along, 2),
                "y": round(ay + dy * along, 2),
                "angle": _heading((ax, ay), (bx, by)),
            }
        )
    return result


def _bus_stops(spec: NetworkSpec) -> list[dict[str, Any]]:
    stops = []
    for path in spec.additional_files:
        if "stops" not in path.name:
            continue
        for stop in ET.parse(path).getroot().iter("busStop"):
            if stop.get("id", "").startswith("place_"):
                continue  # places are drawn as buildings, not wagon shelters
            stops.append(
                {
                    "id": stop.get("id"),
                    "lane": stop.get("lane"),
                    "start": float(stop.get("startPos", 0)),
                    "end": float(stop.get("endPos", 0)),
                    "name": stop.get("name"),
                }
            )
    return stops


def _polygons(poly_file: Path | None) -> list[dict[str, Any]]:
    if poly_file is None or not poly_file.is_file():
        return []
    polygons = []
    for poly in ET.parse(poly_file).getroot().iter("poly"):
        kind = next((t for t in POLYGON_TYPES if t in poly.get("type", "")), None)
        if kind is None:
            continue
        shape = [[float(v) for v in p.split(",")[:2]] for p in poly.get("shape", "").split()]
        polygons.append({"type": kind, "shape": _points(shape), "height": None})
    return polygons


def _bounds(*groups: list[dict[str, Any]]) -> list[float]:
    points = [p for group in groups for item in group for p in item["shape"]]
    if not points:
        raise DomainValidationError("The network has no geometry")
    pad = 5.0  # half a lane plus a vehicle width: positions are centres on the lane shapes
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return [
        round(min(xs) - pad, 2),
        round(min(ys) - pad, 2),
        round(max(xs) + pad, 2),
        round(max(ys) + pad, 2),
    ]


def build_geometry(
    net_file: Path, spec: NetworkSpec | None = None, poly_file: Path | None = None
) -> dict[str, Any]:
    """The payload for a network; ``spec`` adds names, signal heads and stops (built networks)."""
    facts = network_facts(net_file)
    crossings = _crossing_shapes(net_file)
    names = {j.tls_id: j.name for j in spec.junctions} if spec else {}
    one_way = set(spec.one_way) if spec else set()
    school = (
        {spec.school_walk.from_edge, spec.school_walk.to_edge}
        if spec and spec.school_walk
        else set()
    )
    lanes = _lanes(facts, {str(e) for e in one_way}, {str(e) for e in school})
    junctions = _junctions(facts, {str(k): v for k, v in names.items()})
    crossing_list = [{"shape": shape, "width": width} for shape, width in crossings.values()]
    return {
        "bounds": _bounds(lanes, junctions),
        "lanes": lanes,
        "edges": _edges(facts),
        "junctions": junctions,
        "tls": (
            _heads(facts, spec, crossings)
            if spec
            else [{"id": i, "name": i, "heads": [], "phases": []} for i in facts.signal_ids()]
        ),
        "crossings": crossing_list,
        "bus_stops": _bus_stops(spec) if spec else [],
        "school_zone": sorted(str(e) for e in school),
        "one_way": sorted(str(e) for e in one_way),
        "polygons": _polygons(poly_file),
        # only where there are any, so other maps' files do not change
        **({"places": _places(facts, spec)} if spec and spec.places else {}),
    }


def cached_geometry(
    folder: Path, net_file: Path, spec: NetworkSpec | None = None, poly_file: Path | None = None
) -> dict[str, Any]:
    """Read ``folder/geometry.json``, (re)building it if it is missing or older than the net."""
    cache = folder / GEOMETRY_FILE
    if cache.is_file() and cache.stat().st_mtime >= net_file.stat().st_mtime:
        loaded: dict[str, Any] = json.loads(cache.read_text(encoding="utf-8"))
        return loaded
    geometry = build_geometry(net_file, spec, poly_file)
    text = json.dumps(geometry, separators=(",", ":"), ensure_ascii=False) + "\n"
    temporary = cache.with_suffix(".tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    temporary.replace(cache)  # atomic: a concurrent reader sees the old file or the new one
    return geometry
