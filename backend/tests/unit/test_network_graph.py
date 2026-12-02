"""Recursive and iterative downstream traversal give identical results, cycles included."""

from __future__ import annotations

import pytest

from synchro.config import Settings
from synchro.control.network_graph import NetworkGraph
from synchro.domain.network_spec import load_network
from synchro.errors import DomainValidationError
from synchro.ids import TlsId

A, B, C, D, E = (TlsId(x) for x in "ABCDE")

GRAPHS: dict[str, list[tuple[TlsId, TlsId]]] = {
    "line": [(A, B), (B, C), (C, D)],
    "branch": [(A, B), (A, C), (B, D), (C, E)],
    "cycle": [(A, B), (B, C), (C, A)],
    "two_way_corridor": [(A, B), (B, A), (B, C), (C, B)],
    "self_loop": [(A, A), (A, B)],
    # DFS visits B before C; C is first met deep (A-B-C) and must be expanded again from A-C
    "shortcut": [(A, B), (B, C), (A, C), (C, D), (D, E)],
    "disconnected": [(A, B), (C, D)],
    "empty": [],
}


@pytest.mark.parametrize("name", sorted(GRAPHS))
def test_recursive_equals_iterative(name: str) -> None:
    graph = NetworkGraph(GRAPHS[name])
    for node in (A, B, C, D, E):
        for depth in range(7):
            assert graph.downstream(node, depth) == graph.downstream_iterative(node, depth), (
                name,
                node,
                depth,
            )


def test_expected_sets() -> None:
    line = NetworkGraph(GRAPHS["line"])
    assert line.downstream(A, 0) == frozenset()
    assert line.downstream(A, 2) == {B, C}
    assert line.downstream(A, 99) == {B, C, D}
    cycle = NetworkGraph(GRAPHS["cycle"])
    assert cycle.downstream(A, 10) == {B, C}  # the start is not "downstream" of itself
    shortcut = NetworkGraph(GRAPHS["shortcut"])
    assert shortcut.downstream(A, 2) == {B, C, D}
    assert shortcut.downstream_iterative(A, 2) == {B, C, D}


def test_negative_depth_is_rejected() -> None:
    graph = NetworkGraph([])
    for method in (graph.downstream, graph.downstream_iterative):
        with pytest.raises(DomainValidationError):
            method(A, -1)


def test_recursion_runs_out_of_stack_where_iteration_does_not() -> None:
    chain = NetworkGraph((TlsId(f"J{i}"), TlsId(f"J{i + 1}")) for i in range(5000))
    assert len(chain.downstream_iterative(TlsId("J0"), 5000)) == 5000
    with pytest.raises(RecursionError):
        chain.downstream(TlsId("J0"), 5000)


def test_synchro_town_graph() -> None:
    town = load_network(Settings(_env_file=None).networks_dir, "synchro_town")
    graph = NetworkGraph.from_links(town.links)
    j1, j2, j3, j4 = (TlsId(f"J{i}") for i in (1, 2, 3, 4))
    assert graph.neighbours(j2) == (j1, j3, j4)
    assert graph.downstream_iterative(j1, 1) == {j2}
    assert graph.downstream_iterative(j1, 2) == {j2, j3, j4}
    for node in (j1, j2, j3, j4):
        for depth in range(5):
            assert graph.downstream(node, depth) == graph.downstream_iterative(node, depth)
