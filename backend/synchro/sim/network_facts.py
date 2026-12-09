"""Static facts about a compiled SUMO network, read with sumolib (never traci).

Safe to import in the API process: it only parses the .net.xml.
"""

from __future__ import annotations

from functools import cached_property, lru_cache
from pathlib import Path
from typing import Any

import sumolib

from synchro.errors import DomainValidationError, NotFoundError

_GREEN = frozenset("Gg")


class NetworkFacts:
    """Lanes, signal programs and reachability of one network file."""

    def __init__(self, net_file: Path) -> None:
        self.net_file = net_file

    @cached_property
    def net(self) -> Any:
        """The parsed sumolib network (loaded on first use)."""
        if not self.net_file.is_file():
            raise NotFoundError(f"Network file {self.net_file.name} is missing; rebuild networks")
        try:
            return sumolib.net.readNet(
                str(self.net_file), withPrograms=True, withPedestrianConnections=True
            )
        except Exception as e:  # sumolib raises assorted parser errors for a bad file
            raise DomainValidationError(f"{self.net_file.name} is not a SUMO network: {e}") from e

    def has_edge(self, edge_id: str) -> bool:
        """Whether the edge exists."""
        return bool(self.net.hasEdge(edge_id))

    def lane_count(self, edge_id: str) -> int:
        """All lanes of an edge, sidewalks included (lane indices 0..n-1)."""
        return len(self.net.getEdge(edge_id).getLanes())

    def car_lanes(self, edge_id: str) -> tuple[int, ...]:
        """Indices of the lanes cars may use."""
        lanes = self.net.getEdge(edge_id).getLanes()
        return tuple(i for i, lane in enumerate(lanes) if lane.allows("passenger"))

    def reachable(self, from_edge: str, to_edge: str) -> bool:
        """Whether a car can drive from one edge to the other."""
        path, _ = self.net.getShortestPath(
            self.net.getEdge(from_edge), self.net.getEdge(to_edge), vClass="passenger"
        )
        return path is not None

    def path(self, from_edge: str, to_edge: str) -> tuple[str, ...]:
        """Edge ids of the shortest car route, or () when there is none."""
        path, _ = self.net.getShortestPath(
            self.net.getEdge(from_edge), self.net.getEdge(to_edge), vClass="passenger"
        )
        return tuple(str(e.getID()) for e in path or ())

    def length(self, edge_id: str) -> float:
        """Length of an edge in metres."""
        return float(self.net.getEdge(edge_id).getLength())

    def signal_ids(self) -> tuple[str, ...]:
        """Ids of every traffic light."""
        return tuple(sorted(t.getID() for t in self.net.getTrafficLights()))

    def signal_states(self, tls_id: str) -> tuple[str, ...]:
        """State string of every phase of the signal's program."""
        programs = self.net.getTLS(tls_id).getPrograms()
        if not programs:
            return ()
        program = programs[sorted(programs)[0]]
        return tuple(str(phase.state) for phase in program.getPhases())

    def green_state_indices(self, tls_id: str) -> tuple[int, ...]:
        """Program indices that show green to something."""
        return tuple(i for i, state in enumerate(self.signal_states(tls_id)) if _GREEN & set(state))


@lru_cache(maxsize=16)
def network_facts(net_file: Path) -> NetworkFacts:
    """Shared, cached facts per network file (parsing a net takes a moment)."""
    return NetworkFacts(net_file)
