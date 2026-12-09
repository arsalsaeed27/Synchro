"""synchro_town: a synthetic corridor with every Tier-1 road feature (SIMULATION.md §1).

Left-hand traffic. Main road runs W-E along y = 0 with a 2 m central median (each carriageway's edge
line is shifted 1 m to its own left; lanes spread further left). Shared nodes (y = 0) are the signals,
the U-turn slot and the two ends; nodes that belong to one carriageway only sit at y = +1 (eastbound)
or y = -1 (westbound).

                     J4W ---- J4 (T, signal) ---- J4E
                               |
          J1N                  |  Masjid Road                J3N (one-way, southbound)
           |       svc road    |                              |
 MW ====== J1 ====(~~~~~~~)=== J2 ======= U (U-turn) ======== J3 ======== ME
           |                   |  School Road (30 km/h,       |
          J1S                 J2S  crossing + walk phase)    J3S
"""

from __future__ import annotations

from netbuild import (
    SCHOOL_SPEED,
    BusStop,
    Conn,
    DemandRole,
    Edge,
    NetworkDesign,
    Node,
    PhaseGroup,
    Place,
    Signal,
)

MEDIAN_OFFSET = 1.0
TAPER = 6.0
SPACING = 110.0  # between neighbouring signals: about a quarter of the former 400 m
J4_NORTH = 100.0
J4_ARM = 65.0
# straight, left, right, U-turn: the share of vehicles taking each movement at a junction
TURN_SHARES = (0.60, 0.20, 0.17, 0.03)
SIDE = 300.0
MAIN_PRIORITY = 3
SIDE_PRIORITY = 2
SIDE_POCKET = 40.0  # right-turn pocket on single-lane side approaches (M2 tuning)
# M2 tuning: the town has seven side approaches; at the preset's full side rate the network
# grid-locks in RUSH_HOUR. Main-road rates are the preset's, unchanged (docs/results/tuning.md).
SIDE_DEMAND_SCALE = 0.75
SERVICE_PRIORITY = 1
SERVICE_SPEED = 8.33


# the short roads between junctions cannot hold the full preset rates with school and office traffic
DEMAND_SCALE = 0.55

# 3 offices and 3 schools, each on its own road, on the kerb (left-hand) side
PLACES = (
    Place("place_office_boulevard", "Boulevard Office Tower", "office",
          "wb_j1_w", "eb_w_p1", 60, 90, "south"),
    Place("place_office_mall", "Mall Road Offices", "office",
          "j3s_out", "j3s_in", 40, 70, "east"),
    Place("place_office_bazaar", "Bazaar Business Centre", "office",
          "j1n_out", "j1n_in", 40, 70, "west"),
    Place("place_school_main", "Boulevard School", "school",
          "eb_j3_e", "wb_e_j3", 60, 90, "north"),
    Place("place_school_masjid", "Masjid Lane School", "school",
          "j4e_out", "j4e_in", 15, 45, "north"),
    Place("place_school_public", "Public School", "school",
          "j2s_out", "j2s_in", 45, 75, "east"),
)  # fmt: skip


def _node(nodes: dict[str, Node], node_id: str) -> tuple[float, float]:
    n = nodes[node_id]
    return n.x, n.y


def _main(nodes: dict[str, Node], edge_id: str, a: str, b: str, lanes: int) -> Edge:
    """Main-road edge; ends at shared (y = 0) nodes taper into the carriageway line."""
    (ax, ay), (bx, by) = _node(nodes, a), _node(nodes, b)
    sign = 1.0 if bx > ax else -1.0
    off = MEDIAN_OFFSET * sign  # eastbound left = north (+y), westbound left = south (-y)
    pts = [(ax, ay)]
    if ay == 0:
        pts.append((ax + sign * TAPER, off))
    if by == 0:
        pts.append((bx - sign * TAPER, off))
    pts.append((bx, by))
    shape = tuple(pts) if len(pts) > 2 else ()
    return Edge(edge_id, a, b, lanes, priority=MAIN_PRIORITY, shape=shape, name="Main Boulevard")


def _pocket(src: str, dst: str) -> tuple[Conn, ...]:
    """Kerb lane continues; lane 1 feeds lane 1 and the new median-side pocket lane 2."""
    return (Conn(src, dst, 0, 0), Conn(src, dst, 1, 1), Conn(src, dst, 1, 2))


def _straight(src: str, dst: str) -> tuple[Conn, ...]:
    return (Conn(src, dst, 0, 0), Conn(src, dst, 1, 1))


def design() -> NetworkDesign:
    """Return the synchro_town design."""
    node_list = (
        # shared main-road nodes
        Node("MW", -300, 0),
        Node("J1", 0, 0, "traffic_light"),
        Node("J2", SPACING, 0, "traffic_light"),
        Node("U", 158, 0),  # median opening: unsignalised U-turn slot (priority)
        Node("J3", 2 * SPACING, 0, "traffic_light"),
        Node("ME", 2 * SPACING + SIDE, 0),
        # eastbound carriageway (y = +1)
        Node("P1e", -100, MEDIAN_OFFSET),
        Node("SAe", 25, MEDIAN_OFFSET),  # service road diverges
        Node("SBe", 56, MEDIAN_OFFSET),  # service road merges back
        Node("P2e", 64, MEDIAN_OFFSET),
        Node("P3e", 170, MEDIAN_OFFSET),
        # westbound carriageway (y = -1)
        Node("P2w", 148, -MEDIAN_OFFSET),
        Node("P1w", 56, -MEDIAN_OFFSET),
        # side roads
        # start of the side-road right-turn pockets
        Node("Q1n", 0, SIDE_POCKET),
        Node("Q1s", 0, -SIDE_POCKET),
        Node("Q2n", SPACING, SIDE_POCKET),
        Node("Q3s", 2 * SPACING, -SIDE_POCKET),
        Node("J1N", 0, SIDE),
        Node("J1S", 0, -SIDE),
        Node("J4", SPACING, J4_NORTH, "traffic_light"),  # T-junction north of J2
        Node("J4W", SPACING - J4_ARM, J4_NORTH),  # short: must not cross the side roads
        Node("J4E", SPACING + J4_ARM, J4_NORTH),
        Node("J2S", SPACING, -250),  # school road (south of J2)
        Node("J3N", 2 * SPACING, SIDE),  # one-way street feeding J3
        Node("J3S", 2 * SPACING, -SIDE),
    )
    nodes = {n.id: n for n in node_list}

    def side(edge_id: str, a: str, b: str, name: str, **kw: object) -> Edge:
        return Edge(edge_id, a, b, 1, priority=SIDE_PRIORITY, name=name, **kw)  # type: ignore[arg-type]

    def pocket(edge_id: str, a: str, b: str, name: str) -> Edge:
        return Edge(edge_id, a, b, 2, priority=SIDE_PRIORITY, name=name)

    edges = (
        # eastbound main road
        _main(nodes, "eb_w_p1", "MW", "P1e", 2),
        _main(nodes, "eb_p1_j1", "P1e", "J1", 3),
        _main(nodes, "eb_j1_sa", "J1", "SAe", 2),
        _main(nodes, "eb_sa_sb", "SAe", "SBe", 2),
        _main(nodes, "eb_sb_p2", "SBe", "P2e", 2),
        _main(nodes, "eb_p2_j2", "P2e", "J2", 3),
        _main(nodes, "eb_j2_u", "J2", "U", 2),
        _main(nodes, "eb_u_p3", "U", "P3e", 2),
        _main(nodes, "eb_p3_j3", "P3e", "J3", 3),
        _main(nodes, "eb_j3_e", "J3", "ME", 2),
        # westbound main road (no pocket at J3: the north arm there is one-way inbound)
        _main(nodes, "wb_e_j3", "ME", "J3", 2),
        _main(nodes, "wb_j3_u", "J3", "U", 2),
        _main(nodes, "wb_u_p2", "U", "P2w", 2),
        _main(nodes, "wb_p2_j2", "P2w", "J2", 3),
        _main(nodes, "wb_j2_p1", "J2", "P1w", 2),
        _main(nodes, "wb_p1_j1", "P1w", "J1", 3),
        _main(nodes, "wb_j1_w", "J1", "MW", 2),
        # one-lane service road alongside the eastbound carriageway between J1 and J2
        Edge(
            "svc",
            "SAe",
            "SBe",
            1,
            speed=SERVICE_SPEED,
            priority=SERVICE_PRIORITY,
            shape=((25, 1), (32, 20), (49, 20), (56, 1)),
            name="Service Road",
        ),
        # side roads
        side("j1n_in", "J1N", "Q1n", "Bazaar Street"),
        pocket("j1n_in_p", "Q1n", "J1", "Bazaar Street"),
        side("j1n_out", "J1", "J1N", "Bazaar Street"),
        side("j1s_in", "J1S", "Q1s", "Canal Street"),
        pocket("j1s_in_p", "Q1s", "J1", "Canal Street"),
        side("j1s_out", "J1", "J1S", "Canal Street"),
        side("j2n_in", "J4", "Q2n", "Masjid Road"),
        pocket("j2n_in_p", "Q2n", "J2", "Masjid Road"),
        side("j2n_out", "J2", "J4", "Masjid Road"),
        side("j4w_in", "J4W", "J4", "Masjid Lane"),
        side("j4w_out", "J4", "J4W", "Masjid Lane"),
        side("j4e_in", "J4E", "J4", "Masjid Lane"),
        side("j4e_out", "J4", "J4E", "Masjid Lane"),
        side("j2s_in", "J2S", "J2", "School Road", speed=SCHOOL_SPEED, sidewalk=True),
        side("j2s_out", "J2", "J2S", "School Road", speed=SCHOOL_SPEED, sidewalk=True),
        Edge("j3n_in", "J3N", "J3", 2, priority=SIDE_PRIORITY, name="One-way Street"),
        side("j3s_in", "J3S", "Q3s", "Mall Road"),
        pocket("j3s_in_p", "Q3s", "J3", "Mall Road"),
        side("j3s_out", "J3", "J3S", "Mall Road"),
    )

    connections = (
        # pockets, service road, U-turn slot, plain continuations
        *_pocket("eb_w_p1", "eb_p1_j1"),
        *_pocket("eb_sb_p2", "eb_p2_j2"),
        *_pocket("eb_u_p3", "eb_p3_j3"),
        *_pocket("wb_u_p2", "wb_p2_j2"),
        *_pocket("wb_j2_p1", "wb_p1_j1"),
        *_straight("eb_j1_sa", "eb_sa_sb"),
        Conn("eb_j1_sa", "svc", 0, 0),  # kerb lane turns off onto the service road
        *_straight("eb_sa_sb", "eb_sb_p2"),
        Conn("svc", "eb_sb_p2", 0, 0),  # service road merges back (yields)
        *_straight("eb_j2_u", "eb_u_p3"),
        Conn("eb_j2_u", "wb_u_p2", 1, 1),  # U-turn through the median opening
        *_straight("wb_j3_u", "wb_u_p2"),
        # J1 (4-way); U-turns leave from the median-side lane
        Conn("eb_p1_j1", "wb_j1_w", 2, 1),
        Conn("wb_p1_j1", "eb_j1_sa", 2, 1),
        Conn("eb_p1_j1", "j1n_out", 0, 0),
        *_straight("eb_p1_j1", "eb_j1_sa"),
        Conn("eb_p1_j1", "j1s_out", 2, 0),
        Conn("wb_p1_j1", "j1s_out", 0, 0),
        *_straight("wb_p1_j1", "wb_j1_w"),
        Conn("wb_p1_j1", "j1n_out", 2, 0),
        # side pockets: kerb lane = left + through, median-side pocket lane = right turn
        Conn("j1n_in", "j1n_in_p", 0, 0),
        Conn("j1n_in", "j1n_in_p", 0, 1),
        Conn("j1n_in_p", "eb_j1_sa", 0, 0),
        Conn("j1n_in_p", "j1s_out", 0, 0),
        Conn("j1n_in_p", "wb_j1_w", 1, 1),
        Conn("j1s_in", "j1s_in_p", 0, 0),
        Conn("j1s_in", "j1s_in_p", 0, 1),
        Conn("j1s_in_p", "wb_j1_w", 0, 0),
        Conn("j1s_in_p", "j1n_out", 0, 0),
        Conn("j1s_in_p", "eb_j1_sa", 1, 1),
        # J2 (4-way + pedestrian crossing over School Road)
        Conn("eb_p2_j2", "wb_j2_p1", 2, 1),
        Conn("wb_p2_j2", "eb_j2_u", 2, 1),
        Conn("eb_p2_j2", "j2n_out", 0, 0),
        *_straight("eb_p2_j2", "eb_j2_u"),
        Conn("eb_p2_j2", "j2s_out", 2, 0),
        Conn("wb_p2_j2", "j2s_out", 0, 0),
        *_straight("wb_p2_j2", "wb_j2_p1"),
        Conn("wb_p2_j2", "j2n_out", 2, 0),
        Conn("j2n_in", "j2n_in_p", 0, 0),
        Conn("j2n_in", "j2n_in_p", 0, 1),
        Conn("j2n_in_p", "eb_j2_u", 0, 0),
        Conn("j2n_in_p", "j2s_out", 0, 0),
        Conn("j2n_in_p", "wb_j2_p1", 1, 1),
        Conn("j2s_in", "wb_j2_p1", 0, 0),
        Conn("j2s_in", "j2n_out", 0, 0),
        Conn("j2s_in", "eb_j2_u", 0, 1),
        # J3 (one-way street arrives from the north; nothing leaves northwards)
        Conn("eb_p3_j3", "wb_j3_u", 2, 1),
        Conn("wb_e_j3", "eb_j3_e", 1, 1),
        *_straight("eb_p3_j3", "eb_j3_e"),
        Conn("eb_p3_j3", "j3s_out", 2, 0),
        Conn("wb_e_j3", "j3s_out", 0, 0),
        *_straight("wb_e_j3", "wb_j3_u"),
        Conn("j3n_in", "eb_j3_e", 0, 0),
        Conn("j3n_in", "j3s_out", 0, 0),
        Conn("j3n_in", "j3s_out", 1, 0),
        Conn("j3n_in", "wb_j3_u", 1, 1),
        Conn("j3s_in", "j3s_in_p", 0, 0),
        Conn("j3s_in", "j3s_in_p", 0, 1),
        Conn("j3s_in_p", "wb_j3_u", 0, 0),
        Conn("j3s_in_p", "eb_j3_e", 1, 1),
        # J4 (T-junction: Masjid Lane W-E, stem = Masjid Road from J2)
        Conn("j4w_in", "j4e_out", 0, 0),
        Conn("j4w_in", "j2n_in", 0, 0),
        Conn("j4e_in", "j4w_out", 0, 0),
        Conn("j4e_in", "j2n_in", 0, 0),
        Conn("j2n_out", "j4w_out", 0, 0),
        Conn("j2n_out", "j4e_out", 0, 0),
    )

    two_phase = (PhaseGroup("E–W", ("E", "W")), PhaseGroup("N–S", ("N", "S")))
    signals = (
        Signal("J1", "Bazaar Chowk", two_phase),
        Signal(
            "J2",
            "School Chowk",
            (*two_phase, PhaseGroup("WALK", ("P",), fixed_green_sec=15)),
        ),
        Signal("J3", "Mall Chowk", two_phase),
        Signal("J4", "Masjid T-junction", (PhaseGroup("E–W", ("E", "W")), PhaseGroup("S", ("S",)))),
    )

    return NetworkDesign(
        name="synchro_town",
        title="synthetic corridor with every Tier-1 road feature",
        nodes=node_list,
        edges=edges,
        connections=connections,
        signals=signals,
        origins=(
            DemandRole("eb_w_p1", "main_eb"),
            DemandRole("wb_e_j3", "main_wb"),
            DemandRole("j1n_in", "side"),
            DemandRole("j1s_in", "side"),
            DemandRole("j4w_in", "side"),
            DemandRole("j4e_in", "side"),
            DemandRole("j2s_in", "school"),
            DemandRole("j3n_in", "side"),
            DemandRole("j3s_in", "side"),
        ),
        sinks=(
            DemandRole("eb_j3_e", "main_e"),
            DemandRole("wb_j1_w", "main_w"),
            DemandRole("j1n_out", "side"),
            DemandRole("j1s_out", "side"),
            DemandRole("j4w_out", "side"),
            DemandRole("j4e_out", "side"),
            DemandRole("j2s_out", "side"),
            DemandRole("j3s_out", "side"),
        ),
        crossings=(("J2", ("j2s_in", "j2s_out")),),
        bus_stops=(
            BusStop(
                "ws_eb", "eb_sa_sb", 0, 3, 17, "Wagon stop (eastbound)", "eb_w_p1", "eb_j3_e"
            ),
            BusStop("ws_wb", "wb_j3_u", 0, 15, 35, "Wagon stop (westbound)", "wb_e_j3", "wb_j1_w"),
        ),
        school_walk=("j2s_in", "j2s_out"),
        side_demand_scale=SIDE_DEMAND_SCALE,
        one_way=("j3n_in", "svc"),
        free_left=True,
        never_teleport=True,
        wait_at_stop_line=True,
        demand_scale=DEMAND_SCALE,
        places=PLACES,
        turn_shares=TURN_SHARES,
        readme=(
            "A short synthetic corridor (main road W–E) with three signalised junctions "
            f"J1, J2, J3 {SPACING:.0f} m apart plus a signalised T-junction J4 north of J2. Used for "
            "coordination, incidents and the school-dismissal scenario."
        ),
        features=(
            "3 offices and 3 schools with a drop-off stop in front of each (see network.json)",
            "main road W→E, 2+2 lanes, 2 m central median, 50 km/h",
            f"signalised junctions J1 (x=0), J2 (x={SPACING:.0f}), J3 (x={2 * SPACING:.0f}); short right-turn pockets "
            "on the main approaches (not westbound at J3: no right turn into the one-way street)",
            "one-lane service road (`svc`, 30 km/h) alongside the eastbound carriageway "
            "between J1 and J2, joining at both ends",
            "signalised T-junction J4 on Masjid Road north of J2 (two phases: E–W, S)",
            "one-way street (`j3n_in`, 2 lanes, southbound) feeding the main road at J3",
            "unsignalised median U-turn slot at node `U` (x=158, eastbound → westbound)",
            "school zone: School Road south of J2 at 30 km/h with sidewalks and a "
            "pedestrian crossing at J2 that has its own WALK phase",
            "two wagon stops (`busStop`) on the kerb lane: `ws_eb` (eastbound, between J1 "
            "and J2), `ws_wb` (westbound, between J3 and U)",
            f"{SIDE_POCKET:.0f} m right-turn pockets on the side approaches Bazaar St, Canal St, "
            "Masjid Road and Mall Road",
            "free left turn from the kerb lane at every signal (yields to crossing traffic and "
            "pedestrians); a waiting straight-on vehicle in that lane also holds up those behind",
            "seeded turn choice per approach: straight 60 %, left 20 %, right 17 %, U-turn 3 % "
            "(re-normalised over the movements that exist; at most one U-turn per trip)",
            f"side-road demand is the preset rate x {SIDE_DEMAND_SCALE} (M2 tuning)",
        ),
    )
