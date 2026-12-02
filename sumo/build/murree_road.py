"""murree_road: SYNTHETIC four-junction corridor modelled on Murree Road, Rawalpindi.

Why synthetic (docs/design-changes.md): in OpenStreetMap (read 2026-12-02) the real chowks are not
four at-grade signalised junctions: Murree Road passes UNDER Committee Chowk in a tunnel, crosses
Chandni Chowk on a flyover (with the Metro Bus on another bridge), and the only signal at 6th Road
is on 6th Road itself. Importing it gives no corridor that signal control could act on.

What is taken from OpenStreetMap (© OpenStreetMap contributors, ODbL 1.0): the junction and side
road names, and the distances measured along Murree Road between Sixth Road, Chandni Chowk and
Committee Chowk. Everything else (lanes, pockets, side-road lengths, signals) is our design.

Layout (left-hand traffic): the main road runs west (Saddar) to east (Faizabad).

   Committee Chowk ---2120 m--- Chandni Chowk ---1230 m--- Sixth Road Chowk ---800 m--- Rawal Road Mor
"""

from __future__ import annotations

from dataclasses import dataclass

from netbuild import (
    BusStop,
    Conn,
    DemandRole,
    Edge,
    NetworkDesign,
    Node,
    PhaseGroup,
    Signal,
)

MEDIAN_OFFSET = 1.5
TAPER = 15.0
POCKET = 80.0
SIDE_LENGTH = 250.0
ENTRY = 300.0
MAIN_LANES = 3
MAIN_PRIORITY = 3
SIDE_PRIORITY = 2
SIDE_DEMAND_SCALE = 0.75


@dataclass(frozen=True)
class Chowk:
    """One junction of the corridor."""

    id: str
    name: str
    x: float
    north_road: str
    south_road: str


# distances measured along Murree Road in OpenStreetMap; the first one is an ASSUMPTION (800 m):
# OSM places the road called "Rawal Road" beside Chandni Chowk, not north of Sixth Road
CHOWKS = (
    Chowk("CC", "Committee Chowk", 0.0, "Iqbal Road", "Abdul Hameed Khan Road"),
    Chowk("CH", "Chandni Chowk", 2120.0, "Commercial Market Road", "Iran Road"),
    Chowk("SR", "Sixth Road Chowk", 3350.0, "6th Road", "6th Road"),
    Chowk("RR", "Rawal Road Mor", 4150.0, "Rawal Road", "Rawal Road"),
)
WEST = CHOWKS[0].x - ENTRY
EAST = CHOWKS[-1].x + ENTRY


def _carriageway(edge_id: str, a: Node, b: Node, lanes: int) -> Edge:
    """A main-road edge shifted to its own left of the median; tapers into shared (y = 0) nodes."""
    sign = 1.0 if b.x > a.x else -1.0
    offset = MEDIAN_OFFSET * sign
    points = [(a.x, a.y)]
    if a.y == 0:
        points.append((a.x + sign * TAPER, offset))
    if b.y == 0:
        points.append((b.x - sign * TAPER, offset))
    points.append((b.x, b.y))
    shape = tuple(points) if len(points) > 2 else ()
    return Edge(edge_id, a.id, b.id, lanes, priority=MAIN_PRIORITY, shape=shape, name="Murree Road")


def _main_direction(
    prefix: str, stations: list[Node], pockets: list[Node]
) -> tuple[list[Edge], list[Conn], list[str], list[str]]:
    """Edges and pocket openings of one carriageway.

    ``stations`` are the fringe and chowk nodes in travel order, ``pockets`` the pocket start node
    before each chowk. Returns the edges, connections, the approach edge and the exit edge per chowk.
    """
    edges: list[Edge] = []
    cons: list[Conn] = []
    approaches: list[str] = []
    exits: list[str] = []
    for k, pocket in enumerate(pockets):
        before, chowk = stations[k], stations[k + 1]
        link, approach = f"{prefix}{k}", f"{prefix}{k}_p"
        edges.append(_carriageway(link, before, pocket, MAIN_LANES))
        edges.append(_carriageway(approach, pocket, chowk, MAIN_LANES + 1))
        cons += [Conn(link, approach, i, i) for i in range(MAIN_LANES)]
        cons.append(Conn(link, approach, MAIN_LANES - 1, MAIN_LANES))  # the pocket lane
        approaches.append(approach)
        exits.append(f"{prefix}{k + 1}")
    edges.append(_carriageway(exits[-1], stations[-2], stations[-1], MAIN_LANES))
    return edges, cons, approaches, exits


def design() -> NetworkDesign:
    """Return the murree_road design."""
    west, east = Node("MW", WEST, 0), Node("ME", EAST, 0)
    chowk_nodes = [Node(c.id, c.x, 0, "traffic_light") for c in CHOWKS]
    eb_pockets = [Node(f"E{c.id}", c.x - POCKET, MEDIAN_OFFSET) for c in CHOWKS]
    wb_pockets = [Node(f"W{c.id}", c.x + POCKET, -MEDIAN_OFFSET) for c in reversed(CHOWKS)]
    side_nodes = [Node(f"{c.id}N", c.x, SIDE_LENGTH) for c in CHOWKS]
    side_nodes += [Node(f"{c.id}S", c.x, -SIDE_LENGTH) for c in CHOWKS]
    nodes = (west, east, *chowk_nodes, *eb_pockets, *wb_pockets, *side_nodes)

    eb_edges, eb_cons, eb_in, eb_out = _main_direction("eb", [west, *chowk_nodes, east], eb_pockets)
    wb_edges, wb_cons, wb_in, wb_out = _main_direction(
        "wb", [east, *reversed(chowk_nodes), west], wb_pockets
    )
    # westbound lists run east-to-west: index them by chowk in west-to-east order
    wb_in, wb_out = wb_in[::-1], wb_out[::-1]

    edges = eb_edges + wb_edges
    cons = eb_cons + wb_cons
    signals = []
    origins = [DemandRole("eb0", "main_eb"), DemandRole("wb0", "main_wb")]
    sinks = [DemandRole(eb_out[-1], "main_e"), DemandRole(wb_out[0], "main_w")]
    for k, chowk in enumerate(CHOWKS):
        n_in, n_out = f"{chowk.id}_n_in", f"{chowk.id}_n_out"
        s_in, s_out = f"{chowk.id}_s_in", f"{chowk.id}_s_out"
        for edge_id, a, b, road in (
            (n_in, f"{chowk.id}N", chowk.id, chowk.north_road),
            (n_out, chowk.id, f"{chowk.id}N", chowk.north_road),
            (s_in, f"{chowk.id}S", chowk.id, chowk.south_road),
            (s_out, chowk.id, f"{chowk.id}S", chowk.south_road),
        ):
            edges.append(Edge(edge_id, a, b, 2, priority=SIDE_PRIORITY, name=road))
        # main road: kerb lane may turn left, lanes 0-2 go straight, the pocket turns right
        for approach, onward, left, right in (
            (eb_in[k], eb_out[k], n_out, s_out),
            (wb_in[k], wb_out[k], s_out, n_out),
        ):
            cons.append(Conn(approach, left, 0, 0))
            cons += [Conn(approach, onward, i, i) for i in range(MAIN_LANES)]
            cons.append(Conn(approach, right, MAIN_LANES, 1))
        # side roads: kerb lane left + straight, median lane right
        cons += [
            Conn(n_in, eb_out[k], 0, 0),  # heading south, left = east
            Conn(n_in, s_out, 0, 0),
            Conn(n_in, wb_out[k], 1, MAIN_LANES - 1),
            Conn(s_in, wb_out[k], 0, 0),  # heading north, left = west
            Conn(s_in, n_out, 0, 0),
            Conn(s_in, eb_out[k], 1, MAIN_LANES - 1),
        ]
        signals.append(
            Signal(
                chowk.id,
                chowk.name,
                (PhaseGroup("E–W", ("E", "W")), PhaseGroup("N–S", ("N", "S"))),
            )
        )
        origins += [DemandRole(n_in, "side"), DemandRole(s_in, "side")]
        sinks += [DemandRole(n_out, "side"), DemandRole(s_out, "side")]

    return NetworkDesign(
        name="murree_road",
        title="synthetic corridor modelled on Murree Road, Rawalpindi",
        nodes=nodes,
        edges=tuple(edges),
        connections=tuple(cons),
        signals=tuple(signals),
        origins=tuple(origins),
        sinks=tuple(sinks),
        bus_stops=(
            BusStop("ws_eb", "eb1", 0, 400, 420, "Wagon stop (to Faizabad)", "eb0", eb_out[-1]),
            BusStop("ws_wb", "wb2", 0, 600, 620, "Wagon stop (to Saddar)", "wb0", wb_out[0]),
        ),
        side_demand_scale=SIDE_DEMAND_SCALE,
        readme=_README,
        features=(
            "four signalised junctions, west to east: Committee Chowk, Chandni Chowk, Sixth Road "
            "Chowk, Rawal Road Mor (spacing 2120 m, 1230 m, 800 m)",
            "main road 3+3 lanes with a median and an 80 m right-turn pocket before every signal, "
            "50 km/h",
            "side roads 250 m, 2 lanes each way (kerb lane left + straight, median lane right)",
            "two wagon stops on the kerb lane",
            f"side-road demand is the preset rate x {SIDE_DEMAND_SCALE}",
        ),
    )


_README = """\
**This is a synthetic model, not a map import.**

## Why not the real map
OpenStreetMap data for the corridor was downloaded and converted with netconvert on 2026-12-02
(bounding box: longitude 73.055 to 73.095, latitude 33.610 to 33.664, five tiles from
api.openstreetmap.org, because the Overpass servers used by osmGet.py did not answer). Murree Road
could be driven end to end in both directions, but the four chowks are not four at-grade signalised
junctions:

- Committee Chowk: Murree Road passes underneath in a tunnel.
- Chandni Chowk: through traffic uses the Chandni Chowk Flyover; the Metro Bus track is a bridge
  above; no signal.
- 6th Road: the mapped signal is on 6th Road itself, without Murree Road.
- Only the junction with Rawal Road (beside Chandni Chowk) has signals on Murree Road.

## What comes from OpenStreetMap
© OpenStreetMap contributors, data available under the Open Database License (ODbL) 1.0,
https://www.openstreetmap.org/copyright

- Chowk and side road names.
- Distances along Murree Road: Sixth Road to Chandni Chowk about 1230 m, Chandni Chowk to Committee
  Chowk about 2120 m (measured to the nearest 10 m on the imported road).

## Assumptions (please check them)
- Rawal Road Mor is placed 800 m north-east of Sixth Road Chowk, following the order in the project
  specification. OpenStreetMap shows the road named Rawal Road next to Chandni Chowk instead.
- The road is drawn straight; the real one runs north-east to south-west.
- Lane counts, pocket lengths, side road lengths and signal plans are our own design.
"""
