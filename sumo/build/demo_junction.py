"""demo_junction: one signalised 4-way junction for testing and tuning (SIMULATION.md §1).

Layout (left-hand traffic, lane 0 = kerb lane, highest index = median side):

            N (0, 300)
               |
 W (-300,0) -- C -- E (300, 0)        main road W-E, side road N-S, all arms 300 m
               |
            S (0, -300)

Main approaches (W, E) get a 50 m right-turn pocket (an extra median-side lane). Right turns cross
oncoming traffic in Pakistan, so they are permissive ('g') in the two-phase plan.
"""

from __future__ import annotations

from netbuild import Conn, DemandRole, Edge, NetworkDesign, Node, PhaseGroup, Signal

ARM = 300.0
POCKET = 50.0
MAIN_PRIORITY = 3
SIDE_PRIORITY = 2


def design() -> NetworkDesign:
    """Return the demo_junction design."""
    nodes = (
        Node("C", 0, 0, "traffic_light"),
        Node("N", 0, ARM),
        Node("S", 0, -ARM),
        Node("E", ARM, 0),
        Node("W", -ARM, 0),
        Node("PW", -POCKET, 0),  # start of the eastbound right-turn pocket
        Node("PE", POCKET, 0),  # start of the westbound right-turn pocket
    )
    edges = (
        Edge("w_in", "W", "PW", 2, name="Main Road", priority=MAIN_PRIORITY),
        Edge("w_in_p", "PW", "C", 3, name="Main Road", priority=MAIN_PRIORITY),
        Edge("w_out", "C", "W", 2, name="Main Road", priority=MAIN_PRIORITY),
        Edge("e_in", "E", "PE", 2, name="Main Road", priority=MAIN_PRIORITY),
        Edge("e_in_p", "PE", "C", 3, name="Main Road", priority=MAIN_PRIORITY),
        Edge("e_out", "C", "E", 2, name="Main Road", priority=MAIN_PRIORITY),
        Edge("n_in", "N", "C", 2, name="Side Road", priority=SIDE_PRIORITY),
        Edge("n_out", "C", "N", 2, name="Side Road", priority=SIDE_PRIORITY),
        Edge("s_in", "S", "C", 2, name="Side Road", priority=SIDE_PRIORITY),
        Edge("s_out", "C", "S", 2, name="Side Road", priority=SIDE_PRIORITY),
    )
    connections = (
        # pocket openings: kerb lane continues, lane 1 feeds lanes 1 and 2 (pocket)
        Conn("w_in", "w_in_p", 0, 0),
        Conn("w_in", "w_in_p", 1, 1),
        Conn("w_in", "w_in_p", 1, 2),
        Conn("e_in", "e_in_p", 0, 0),
        Conn("e_in", "e_in_p", 1, 1),
        Conn("e_in", "e_in_p", 1, 2),
        # from W (heading east): left = north, right = south
        Conn("w_in_p", "n_out", 0, 0),
        Conn("w_in_p", "e_out", 0, 0),
        Conn("w_in_p", "e_out", 1, 1),
        Conn("w_in_p", "s_out", 2, 1),
        # from E (heading west): left = south, right = north
        Conn("e_in_p", "s_out", 0, 0),
        Conn("e_in_p", "w_out", 0, 0),
        Conn("e_in_p", "w_out", 1, 1),
        Conn("e_in_p", "n_out", 2, 1),
        # from N (heading south): left = east, right = west (shared lane 1)
        Conn("n_in", "e_out", 0, 0),
        Conn("n_in", "s_out", 0, 0),
        Conn("n_in", "s_out", 1, 1),
        Conn("n_in", "w_out", 1, 1),
        # from S (heading north): left = west, right = east (shared lane 1)
        Conn("s_in", "w_out", 0, 0),
        Conn("s_in", "n_out", 0, 0),
        Conn("s_in", "n_out", 1, 1),
        Conn("s_in", "e_out", 1, 1),
    )
    signals = (
        Signal(
            "C",
            "Demo Junction",
            (PhaseGroup("E–W", ("E", "W")), PhaseGroup("N–S", ("N", "S"))),
        ),
    )
    return NetworkDesign(
        name="demo_junction",
        title="single signalised 4-way junction",
        nodes=nodes,
        edges=edges,
        connections=connections,
        signals=signals,
        origins=(
            DemandRole("w_in", "main_eb"),
            DemandRole("e_in", "main_wb"),
            DemandRole("n_in", "side"),
            DemandRole("s_in", "side"),
        ),
        sinks=(
            DemandRole("e_out", "main_e"),
            DemandRole("w_out", "main_w"),
            DemandRole("n_out", "side"),
            DemandRole("s_out", "side"),
        ),
        readme=(
            "One signalised 4-way junction `C` used for testing and tuning the controllers. "
            "Main road W–E, side road N–S; every arm is 300 m with 2 lanes per direction, "
            "50 km/h."
        ),
        features=(
            "4-way signalised junction `C`, arms 300 m, 2 lanes per approach, 50 km/h",
            "50 m right-turn pocket (extra median-side lane) on both main approaches (W, E)",
            "two-phase plan E–W / N–S with permissive right turns ('g'), left-hand traffic",
        ),
    )
