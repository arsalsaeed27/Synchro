"""Directed graph of signalised junctions, built from the road links between them (F3).

``downstream`` answers "which junctions can traffic leaving J reach within ``depth`` links?" in two
equivalent ways:

* ``downstream`` — recursive depth-first search, kept as the readable reference;
* ``downstream_iterative`` — breadth-first search with an explicit queue, used in production.

SC: recursion vs iteration. Python has a bounded call stack (about 1000 frames) and no tail-call
elimination, so the recursive version raises ``RecursionError`` on a long enough chain of junctions,
while the iterative version only uses heap memory (tested with 5000 junctions in
``tests/unit/test_network_graph.py``). Java behaves the same way (``StackOverflowError``).
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable

from synchro.domain.network_spec import LinkSpec
from synchro.errors import DomainValidationError
from synchro.ids import TlsId


class NetworkGraph:
    """Junctions as nodes, road links as directed edges."""

    def __init__(self, edges: Iterable[tuple[TlsId, TlsId]]) -> None:
        adjacency: dict[TlsId, set[TlsId]] = {}
        for source, target in edges:
            adjacency.setdefault(source, set()).add(target)
        # SC: defensive copy + immutability — callers get tuples, never the sets built here.
        self._adjacency: dict[TlsId, tuple[TlsId, ...]] = {
            node: tuple(sorted(targets)) for node, targets in adjacency.items()
        }

    @classmethod
    def from_links(cls, links: Iterable[LinkSpec]) -> NetworkGraph:
        """Graph of a network's signal-to-signal links."""
        return cls((link.from_tls, link.to_tls) for link in links)

    def neighbours(self, junction: TlsId) -> tuple[TlsId, ...]:
        """Junctions one link downstream."""
        return self._adjacency.get(junction, ())

    def downstream(self, junction: TlsId, depth: int) -> frozenset[TlsId]:
        """Junctions reachable in 1..``depth`` links (recursive reference implementation)."""
        _check_depth(depth)
        # shallowest level at which each junction has been reached so far
        best: dict[TlsId, int] = {junction: 0}

        # SC: recursion — the base cases are the depth guard and "no neighbour reached sooner
        # than before"; the second also guards against cycles, because going round a loop can
        # only reach a junction at a LARGER level. A plain visited set would be wrong here: a
        # junction first met deep down a long path must be expanded again if a shorter path
        # reaches it, or junctions within the depth limit get lost.
        def visit(node: TlsId, level: int) -> None:
            if level >= depth:
                return
            for nxt in self.neighbours(node):
                if level + 1 < best.get(nxt, depth + 1):
                    best[nxt] = level + 1
                    visit(nxt, level + 1)

        visit(junction, 0)
        return frozenset(best) - {junction}

    def downstream_iterative(self, junction: TlsId, depth: int) -> frozenset[TlsId]:
        """Same set as ``downstream``, by breadth-first search with an explicit queue."""
        _check_depth(depth)
        reached: set[TlsId] = {junction}
        frontier: deque[tuple[TlsId, int]] = deque([(junction, 0)])
        # SC: iteration — the queue replaces the call stack; breadth-first order means the first
        # visit of a junction is already by a shortest path.
        while frontier:
            node, level = frontier.popleft()
            if level >= depth:
                continue
            for nxt in self.neighbours(node):
                if nxt not in reached:
                    reached.add(nxt)
                    frontier.append((nxt, level + 1))
        return frozenset(reached) - {junction}


def _check_depth(depth: int) -> None:
    if depth < 0:
        raise DomainValidationError(f"depth must be >= 0, got {depth}")
