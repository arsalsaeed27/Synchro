"""Signal-to-signal road links, computed from the built net (used for coordination and incidents).

A *link* J>K is the road from signal J to the next signal K: every edge a vehicle can use after
leaving J before reaching K's stop line, without passing another signal. All lengths and times are
read from the compiled .net.xml, never typed by hand.
"""

from __future__ import annotations

import heapq
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

SPACE_PER_VEHICLE_M = 7.5  # average vehicle length + standstill gap, for link capacity


@dataclass(frozen=True)
class EdgeInfo:
    """What link computation needs to know about one road edge."""

    src: str
    dst: str
    length: float
    speed: float
    lanes: int  # lanes open to cars


Graph = dict[str, set[str]]


def _reach(start: Iterable[str], graph: Graph, stop: Callable[[str], bool]) -> set[str]:
    """Edges reachable from ``start`` following ``graph``; edges where ``stop`` is true are leaves."""
    seen: set[str] = set()
    todo = list(start)
    while todo:
        edge = todo.pop()
        if edge in seen:
            continue
        seen.add(edge)
        if not stop(edge):
            todo.extend(graph.get(edge, ()))
    return seen


def _cheapest(
    start: Iterable[tuple[str, float]],
    graph: Graph,
    cost: Callable[[str], float],
    allowed: set[str],
) -> dict[str, float]:
    """Dijkstra over edges: lowest accumulated cost from the start set."""
    best: dict[str, float] = {}
    heap = [(c, e) for e, c in start]
    heapq.heapify(heap)
    while heap:
        total, edge = heapq.heappop(heap)
        if edge in best:
            continue
        best[edge] = total
        for nxt in graph.get(edge, ()):
            if nxt in allowed and nxt not in best:
                heapq.heappush(heap, (total + cost(nxt), nxt))
    return best


def successors_and_predecessors(
    connections: Iterable[tuple[str, str]], edges: dict[str, EdgeInfo]
) -> tuple[Graph, Graph]:
    """Edge-to-edge adjacency in both directions."""
    succ: Graph = {}
    pred: Graph = {}
    for a, b in connections:
        if a in edges and b in edges:
            succ.setdefault(a, set()).add(b)
            pred.setdefault(b, set()).add(a)
    return succ, pred


def upstream_edges(
    approach_edge: str, edges: dict[str, EdgeInfo], pred: Graph, signals: set[str]
) -> list[str]:
    """The approach edge and everything feeding it back to the previous signal or the fringe."""
    return sorted(_reach([approach_edge], pred, lambda e: edges[e].src in signals))


def signal_links(
    edges: dict[str, EdgeInfo],
    succ: Graph,
    pred: Graph,
    approaches: dict[tuple[str, str], str],  # (signal, compass side) -> approach edge
) -> list[dict[str, Any]]:
    """One entry per (upstream signal, downstream signal, arm)."""
    signals = {tls for tls, _ in approaches}
    approach_of = {edge: key for key, edge in approaches.items()}
    links: list[dict[str, Any]] = []
    for source in sorted(signals):
        exits = sorted(e for e, info in edges.items() if info.src == source)
        forward = _reach(exits, succ, lambda e: edges[e].dst in signals)
        for last in sorted(forward):
            if last not in approach_of:
                continue
            target, side = approach_of[last]
            if target == source:
                continue  # a median U-turn back to the same signal is not a link
            backward = _reach([last], pred, lambda e: edges[e].src in signals)
            members = forward & backward
            starts = [e for e in exits if e in members]
            times = _cheapest(
                [(e, edges[e].length / edges[e].speed) for e in starts],
                succ,
                lambda e: edges[e].length / edges[e].speed,
                members,
            )
            lengths = _cheapest(
                [(e, edges[e].length) for e in starts], succ, lambda e: edges[e].length, members
            )
            # distance from the END of each edge to the stop line at the target signal
            to_stop = {last: 0.0}
            heap = [(0.0, last)]
            while heap:
                dist, edge = heapq.heappop(heap)
                for previous in pred.get(edge, ()):
                    candidate = dist + edges[edge].length
                    if previous in members and candidate < to_stop.get(previous, float("inf")):
                        to_stop[previous] = candidate
                        heapq.heappush(heap, (candidate, previous))
            capacity = sum(edges[e].length * edges[e].lanes for e in members) / SPACE_PER_VEHICLE_M
            links.append(
                {
                    "id": f"{source}>{target}:{side}",
                    "from": source,
                    "to": target,
                    "to_approach": side,
                    "entry_edges": starts,
                    "edges": [
                        {
                            "id": e,
                            "length": round(edges[e].length, 2),
                            "to_stop": round(to_stop[e], 2),
                        }
                        for e in sorted(members)
                    ],
                    "length_m": round(lengths[last], 1),
                    "free_flow_sec": round(times[last], 1),
                    "capacity_veh": max(1, int(capacity)),
                }
            )
    return links
