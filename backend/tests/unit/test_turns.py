"""Seeded turn choice and the free left turn on synchro_town (uses the committed network)."""

from __future__ import annotations

import random
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import pytest

from synchro.domain.enums import DemandType
from synchro.domain.network_spec import NetworkSpec, TurnPlan, TurnShares, load_network
from synchro.domain.value_objects import ScenarioSpec
from synchro.errors import DomainValidationError
from synchro.sim.demand_generator import build_trips_xml, turn_route

NETWORKS = Path(__file__).resolve().parents[3] / "sumo" / "networks"


def town() -> NetworkSpec:
    return load_network(NETWORKS, "synchro_town")


def plan() -> TurnPlan:
    turns = town().turns
    assert turns is not None
    return turns


def trips(seed: int, network: str = "synchro_town") -> str:
    scenario = ScenarioSpec("t", network, DemandType.RUSH_HOUR, 900, seed)
    return build_trips_xml(scenario, load_network(NETWORKS, network))


def test_turn_choice_is_deterministic_for_a_seed() -> None:
    assert trips(2026) == trips(2026)
    assert trips(2026) != trips(2027)


def test_only_the_town_uses_turn_choice() -> None:
    assert "<route " in trips(1)
    for name in ("demo_junction", "murree_road"):
        assert load_network(NETWORKS, name).turns is None
        assert "<route " not in trips(1, name)


def test_movements_follow_the_configured_shares() -> None:
    rng = random.Random(7)
    taken: Counter[str] = Counter()
    for _ in range(4000):
        route = turn_route(rng, "eb_w_p1", plan())
        moves = plan().movements["eb_p1_j1"]
        following = route[route.index("eb_p1_j1") + 1]
        taken[next(m for m, edge in moves.items() if edge == following)] += 1
    shares = plan().shares
    for movement in ("straight", "left", "right", "u_turn"):
        assert taken[movement] / 4000 == pytest.approx(shares.of(movement), abs=0.025)


def test_every_route_leaves_the_map_with_at_most_one_u_turn() -> None:
    turns = plan()
    u_turns = {(edge, m["u_turn"]) for edge, m in turns.movements.items() if "u_turn" in m}
    sinks = {s.edge for s in town().sinks}
    for origin in town().origins:
        rng = random.Random(3)
        for _ in range(500):
            route = turn_route(rng, origin.edge, turns)
            assert route[-1] in sinks
            assert sum(pair in u_turns for pair in zip(route, route[1:], strict=False)) <= 1


@pytest.mark.parametrize("shares", [(0.6, 0.2, 0.2, 0.1), (1.1, -0.1, 0.0, 0.0)])
def test_bad_shares_are_rejected(shares: tuple[float, float, float, float]) -> None:
    with pytest.raises(DomainValidationError):
        TurnShares(*shares)


def test_kerb_lane_left_turns_never_face_a_red() -> None:
    root = ET.parse(NETWORKS / "synchro_town" / "synchro_town.net.xml").getroot()
    lefts = [
        (c.get("tl", ""), int(c.get("linkIndex", "-1")), c.get("from", ""), c.get("to", ""))
        for c in root.iter("connection")
        if c.get("tl") and c.get("dir") in ("l", "L") and not c.get("from", "").startswith(":")
    ]
    programs = {t.get("id"): [p.get("state", "") for p in t] for t in root.iter("tlLogic")}
    assert lefts
    # a left turn over the school crossing must stop while pupils walk (BUG-034): it is signalled
    crossed = {("J2", "j2s_in", "wb_j2_p1"), ("J2", "wb_p2_j2", "j2s_out")}
    for tls, index, src, dst in lefts:
        states = {state[index] for state in programs[tls]}
        if (tls, src, dst) in crossed:
            assert "r" in states
        else:
            assert states == {"g"}
