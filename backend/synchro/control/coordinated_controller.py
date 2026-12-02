"""CoordinatedController: an AdaptiveController that also looks at its neighbours."""

from __future__ import annotations

from collections.abc import Mapping

from synchro.control.adaptive_controller import AdaptiveController
from synchro.control.safety_guard import SafetyGuard
from synchro.control.signal_controller import IncidentView, ScoreAdjuster
from synchro.domain.network_spec import JunctionSpec
from synchro.domain.value_objects import (
    JunctionState,
    NetworkState,
    PhaseCommand,
    ScoreWeights,
    TimingLimits,
)


# SC: polymorphism — the runner calls decide()/observe_network() on a SignalController; for this
# subclass the inherited decision algorithm reaches the overridden hooks below, so coordination is
# added without copying or editing the algorithm (Java: protected methods overridden in a subclass).
class CoordinatedController(AdaptiveController):
    """Adds the spillback guard and the green wave through the adaptive controller's hooks."""

    def __init__(
        self,
        junction: JunctionSpec,
        guard: SafetyGuard,
        limits: TimingLimits,
        weights: ScoreWeights,
        coordination: ScoreAdjuster,
        incidents: IncidentView | None = None,
    ) -> None:
        super().__init__(junction, guard, limits, weights, incidents=incidents)
        self._coordination = coordination
        self.network_state = NetworkState()

    def observe_network(self, net: NetworkState) -> None:
        """Keep the latest network-wide measurements for the next decision."""
        self.network_state = net

    def _approach_factors(self) -> Mapping[str, float]:
        return self._coordination.approach_factors(self.network_state)

    def _adjust_scores(self, scores: Mapping[int, float]) -> Mapping[int, float]:
        return self._coordination.adjust_scores(scores, self.network_state)

    def _blocked_phases(self, state: JunctionState) -> frozenset[int]:
        """Phases whose every arm with waiting vehicles feeds a link over the threshold."""
        spilled = self._approach_factors()
        blocked = set()
        for p, phase in enumerate(self.junction.phases):
            busy = [a for a in phase.approaches if self._demand(state, a) > 0]
            if busy and all(a in spilled for a in busy):
                blocked.add(p)
        return frozenset(blocked)

    def _explain(self, cmd: PhaseCommand, state: JunctionState) -> tuple[str, ...]:
        notes = []
        for approach in sorted(self._approach_factors()):
            if self._demand(state, approach) > 0:
                notes.append(self._coordination.spill_note(approach, self.network_state))
        wave = self._coordination.wave_note(cmd.target_phase, self.network_state)
        if wave is not None:
            notes.append(wave)
        return (*super()._explain(cmd, state), *notes)
