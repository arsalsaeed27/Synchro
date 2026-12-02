"""CoordinationModule: spillback guard and green wave between neighbouring junctions (F3, §5).

*Spillback guard.* Every approach feeds a downstream link (by its straight movement, or by its turns
if it cannot go straight). When that link holds more than 85 % of its capacity, the approach's demand
is scaled by ``max(0, 1 - (occ - 0.85) / 0.15)``: at 100 % full its vehicles count for nothing.

*Green wave.* ``offset = link length / free-flow speed``. A junction expects a platoon when either
the detector sees one on an incoming link that will arrive within 10 s, or the upstream junction
turned green one offset ago (and the link is not empty). The phase that serves the platoon's arm
gets +20 %; a detected platoon is also counted as arrivals, so that an arm which is still empty can
win the green before the platoon reaches the stop line.
"""

from __future__ import annotations

import heapq
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from synchro.control.network_graph import NetworkGraph
from synchro.domain.network_spec import LinkSpec, NetworkSpec
from synchro.domain.value_objects import NetworkState
from synchro.errors import DomainValidationError, NotFoundError
from synchro.ids import TlsId

SPILLBACK_THRESHOLD: Final = 0.85
WAVE_BONUS: Final = 0.2
WAVE_WINDOW_SEC: Final = 10.0


@dataclass(frozen=True, slots=True)
class ExpectedPlatoon:
    """A platoon a junction should prepare for."""

    from_tls: TlsId
    eta_sec: float
    size: int | None  # None when only the offset schedule predicts it


class CoordinationModule:
    """One per run; each junction's controller sees it through ``for_junction``."""

    def __init__(
        self,
        network: NetworkSpec,
        *,
        arrival_weight: float,
        spillback_threshold: float = SPILLBACK_THRESHOLD,
    ) -> None:
        if not 0 < spillback_threshold < 1:
            raise DomainValidationError("spillback_threshold must be between 0 and 1")
        self.spillback_threshold = spillback_threshold
        self._arrival_weight = arrival_weight
        self._network = network
        self._links = {link.id: link for link in network.links}
        self._into: dict[TlsId, tuple[LinkSpec, ...]] = {
            j.tls_id: tuple(x for x in network.links if x.to_tls == j.tls_id)
            for j in network.junctions
        }
        self.graph = NetworkGraph.from_links(network.links)
        self._offsets = self._corridor_offsets()
        self._green_since: dict[tuple[TlsId, int], float] = {}

    def for_junction(self, tls_id: TlsId) -> JunctionCoordination:
        """The view one junction's controller uses (the ``ScoreAdjuster`` extension point)."""
        return JunctionCoordination(self, tls_id)

    # ------------------------------------------------------------------------------ spillback
    @staticmethod
    def spill_factor(occupancy: float, threshold: float = SPILLBACK_THRESHOLD) -> float:
        """1 up to the threshold, falling linearly to 0 when the link is 100 % full."""
        if occupancy <= threshold:
            return 1.0
        return max(0.0, 1.0 - (occupancy - threshold) / (1.0 - threshold))

    def approach_factors(self, tls_id: TlsId, net: NetworkState) -> dict[str, float]:
        """Factor (< 1) for every approach of ``tls_id`` that feeds a link over the threshold."""
        factors: dict[str, float] = {}
        for approach in self._network.junction(tls_id).approaches:
            fed = approach.through_links or approach.turn_links
            if not fed:
                continue  # leaves the network: it can never spill back
            values = [
                self.spill_factor(net.link_occupancy.get(i, 0.0), self.spillback_threshold)
                for i in fed
            ]
            factor = sum(values) / len(values)
            if factor < 1.0:
                factors[approach.id] = factor
        return factors

    def fed_occupancy(self, tls_id: TlsId, approach_id: str, net: NetworkState) -> float:
        """Highest occupancy among the links an approach feeds (for explanations)."""
        approach = self._network.junction(tls_id).approach(approach_id)
        fed = approach.through_links or approach.turn_links
        return max((net.link_occupancy.get(i, 0.0) for i in fed), default=0.0)

    # ------------------------------------------------------------------------------ green wave
    def link_offset(self, link_id: str) -> float:
        """Free-flow travel time of a link: how long after upstream turns green to expect them."""
        if link_id not in self._links:
            raise NotFoundError(f"No link {link_id!r}")
        return self._links[link_id].free_flow_sec

    def green_wave_offset(self, tls_id: TlsId) -> int:
        """Free-flow seconds from the corridor's first junction to ``tls_id`` (0 for the first)."""
        return int(round(self._offsets.get(tls_id, 0.0)))

    def _corridor_offsets(self) -> dict[TlsId, float]:
        """Shortest free-flow time from the first junction to every junction reachable from it."""
        if not self._network.junctions:
            return {}
        head = self._network.junctions[0].tls_id
        reachable = self.graph.downstream_iterative(head, len(self._network.junctions)) | {head}
        best: dict[TlsId, float] = {}
        heap: list[tuple[float, TlsId]] = [(0.0, head)]
        while heap:
            total, node = heapq.heappop(heap)
            if node in best:
                continue
            best[node] = total
            for link in self._network.links:
                if link.from_tls == node and link.to_tls in reachable and link.to_tls not in best:
                    heapq.heappush(heap, (total + link.free_flow_sec, link.to_tls))
        return best

    def record_green(self, tls_id: TlsId, phase: int, t: float) -> None:
        """Called by the runner whenever a phase turns green."""
        self._green_since[(tls_id, phase)] = t

    def expected_platoons(self, tls_id: TlsId, net: NetworkState) -> dict[int, ExpectedPlatoon]:
        """Per phase of ``tls_id``: the earliest platoon heading for it."""
        junction = self._network.junction(tls_id)
        expected: dict[int, ExpectedPlatoon] = {}
        for link in self._into.get(tls_id, ()):
            found = self._platoon_on(link, net)
            if found is None:
                continue
            phase = junction.phase_serving(link.to_approach)
            best = expected.get(phase)
            if best is None or (found.size or 0) > (best.size or 0):
                expected[phase] = found
        return expected

    def _platoon_on(self, link: LinkSpec, net: NetworkState) -> ExpectedPlatoon | None:
        measured = net.platoons.get(link.id)
        if measured is not None:
            return ExpectedPlatoon(link.from_tls, measured.eta_sec, measured.size)
        if net.link_occupancy.get(link.id, 0.0) <= 0:
            return None
        upstream = self._network.junction(link.from_tls)
        for approach in upstream.approaches:
            if link.id not in approach.through_links:
                continue
            started = self._green_since.get((link.from_tls, upstream.phase_serving(approach.id)))
            if started is None:
                continue
            eta = started + link.free_flow_sec - net.time_sec
            if abs(eta) <= WAVE_WINDOW_SEC:
                return ExpectedPlatoon(link.from_tls, max(0.0, eta), None)
        return None

    def adjust_scores(
        self, tls_id: TlsId, scores: Mapping[int, float], net: NetworkState
    ) -> dict[int, float]:
        """Boost the phases that expect a platoon (Phase 2 ``adjustScores``)."""
        adjusted = dict(scores)
        for phase, platoon in self.expected_platoons(tls_id, net).items():
            arrivals = self._arrival_weight * (platoon.size or 0)
            adjusted[phase] = (adjusted.get(phase, 0.0) + arrivals) * (1.0 + WAVE_BONUS)
        return adjusted


class JunctionCoordination:
    """CoordinationModule bound to one junction; implements the ``ScoreAdjuster`` protocol."""

    def __init__(self, module: CoordinationModule, tls_id: TlsId) -> None:
        self.module = module
        self.tls_id = tls_id

    def approach_factors(self, net: NetworkState) -> Mapping[str, float]:
        """Spillback factors of this junction's approaches."""
        return self.module.approach_factors(self.tls_id, net)

    def adjust_scores(self, scores: Mapping[int, float], net: NetworkState) -> Mapping[int, float]:
        """Green-wave boost for this junction."""
        return self.module.adjust_scores(self.tls_id, scores, net)

    def spill_note(self, approach_id: str, net: NetworkState) -> str:
        """Human-readable explanation of a spillback factor."""
        occupancy = self.module.fed_occupancy(self.tls_id, approach_id, net)
        return f"SPILLBACK GUARD: Arm {approach_id} downstream {occupancy:.0%} full"

    def wave_note(self, phase: int, net: NetworkState) -> str | None:
        """Explanation of a green-wave boost on ``phase``, if any."""
        platoon = self.module.expected_platoons(self.tls_id, net).get(phase)
        if platoon is None:
            return None
        who = f"platoon of {platoon.size}" if platoon.size else "platoon (offset)"
        return f"GREEN WAVE: {who} from {platoon.from_tls} in {platoon.eta_sec:.0f} s"
