"""Property: both traversals return the same set on any directed graph, at any depth."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from synchro.control.network_graph import NetworkGraph
from synchro.ids import TlsId

NODES = [TlsId(f"J{i}") for i in range(8)]
edges = st.lists(st.tuples(st.sampled_from(NODES), st.sampled_from(NODES)), max_size=30)


@settings(max_examples=300)
@given(edges=edges, start=st.sampled_from(NODES), depth=st.integers(min_value=0, max_value=10))
def test_recursive_and_iterative_agree(
    edges: list[tuple[TlsId, TlsId]], start: TlsId, depth: int
) -> None:
    graph = NetworkGraph(edges)
    assert graph.downstream(start, depth) == graph.downstream_iterative(start, depth)
