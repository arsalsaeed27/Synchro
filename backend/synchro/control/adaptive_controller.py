"""AdaptiveController: demand-responsive signal timing (SIMULATION.md §4, F1).

Every decision interval, for one junction:
1. read the JunctionState (E2 queue + mean waiting time, E1 arrivals since the last decision);
2. [M2] if an emergency vehicle approaches, pre-empt (``preempt``) and skip the rest;
3. capacity factors ``cf_a`` from the incident view (1.0 normal);
4. score each phase: ``Σ_{a ∈ p} cf_a · (w_q·queue_a + w_w·wait_a/10 + w_r·arrivals_a)``;
5. [M2] coordination may adjust the scores (``ScoreAdjuster``);
6. if the current phase is still best and green < max green → EXTEND, else SWITCH to the best other;
7. SafetyGuard makes the command safe (min/max green, yellow + all-red padding).
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import ClassVar, Final

from synchro.control.safety_guard import SafetyGuard
from synchro.control.signal_controller import (
    IncidentView,
    NoIncidents,
    ScoreAdjuster,
    SignalController,
)
from synchro.domain.enums import ControlMode
from synchro.domain.network_spec import JunctionSpec
from synchro.domain.value_objects import (
    JunctionState,
    NetworkState,
    PhaseCommand,
    ScoreWeights,
    TimingLimits,
)

WAIT_SCALE_SEC: Final = 10.0  # waiting time enters the score per 10 s (SIMULATION.md §4)


class AdaptiveController(SignalController):
    """Extends the green while its phase has the highest demand score; otherwise switches."""

    mode: ClassVar[ControlMode] = ControlMode.ADAPTIVE

    def __init__(
        self,
        junction: JunctionSpec,
        guard: SafetyGuard,
        limits: TimingLimits,
        weights: ScoreWeights,
        incidents: IncidentView | None = None,
        coordination: ScoreAdjuster | None = None,
    ) -> None:
        super().__init__(junction)
        self._guard = guard
        self._limits = limits
        self.extend_step_sec = limits.extend_step
        self.weights = weights
        self._incidents: IncidentView = incidents if incidents is not None else NoIncidents()
        self._coordination = coordination
        self.network_state = NetworkState()
        # SC: types of variables — instance variable read by the debug downcast (runtime/debug.py).
        self.last_scores: Mapping[int, float] = MappingProxyType({})

    def observe_network(self, net: NetworkState) -> None:
        """Give the controller the latest network-wide state for coordination (M2)."""
        self.network_state = net

    def decide(self, state: JunctionState, t: int) -> PhaseCommand:
        """Steps 2–7 of the adaptive algorithm."""
        del t  # decisions depend only on the state; t is part of the interface for other modes
        emergency = self._incidents.emergency_approach(state.tls_id)
        if emergency is not None:
            return self.preempt(emergency, state)
        factors = self._incidents.get_capacity_factors(state.tls_id)
        scores = self._coordinate(self._score_phases(state, factors))
        self.last_scores = MappingProxyType(dict(scores))
        return self._guard.enforce(self._choose(state, scores), state)

    def preempt(self, approach: str, state: JunctionState) -> PhaseCommand:
        """EXTENSION POINT (M2): emergency pre-emption for ``approach`` (SIMULATION.md §7).

        Reached only when the incident view reports an emergency vehicle, which nothing does
        before M2 (``NoIncidents``).
        """
        raise NotImplementedError(
            f"Emergency pre-emption for {state.tls_id}/{approach} is delivered in M2"
        )

    def _coordinate(self, scores: Mapping[int, float]) -> Mapping[int, float]:
        """EXTENSION POINT (M2): let CoordinationModule adjust scores; unchanged without one."""
        if self._coordination is None:
            return scores
        return self._coordination.adjust_scores(scores, self.network_state)

    def _score_phases(self, state: JunctionState, factors: Mapping[str, float]) -> dict[int, float]:
        """Demand score per logical phase."""
        w = self.weights
        scores: dict[int, float] = {}
        for p, phase in enumerate(self.junction.phases):
            # SC: types of variables — local variable, lives only during this loop iteration.
            total = 0.0
            for a in phase.approaches:
                # SC: widening conversion — int vehicle counts widen to float without loss
                # (Java: int to double is an implicit widening primitive conversion).
                queue: float = state.queues.get(a, 0)
                arrivals: float = state.arrivals.get(a, 0)
                wait = state.waits.get(a, 0.0)
                demand = w.queue * queue + w.wait * wait / WAIT_SCALE_SEC + w.arrivals * arrivals
                total += factors.get(a, 1.0) * demand
            scores[p] = total
        return scores

    def _choose(self, state: JunctionState, scores: Mapping[int, float]) -> PhaseCommand:
        current = state.current_phase
        others = [p for p in scores if p != current]
        if not others:
            return PhaseCommand("EXTEND", current, self.extend_step_sec, "only one phase")
        best = max(others, key=lambda p: (scores[p], -p))  # ties: lowest phase index
        cur_name, best_name = self.phase_name(current), self.phase_name(best)
        q_cur, q_best = self._phase_queue(state, current), self._phase_queue(state, best)
        detail = (
            f"queue {q_cur} veh vs {q_best} (score {scores[current]:.1f} vs {scores[best]:.1f})"
        )
        if state.elapsed_green_sec >= self._limits.max_green:
            return PhaseCommand(
                "SWITCH",
                best,
                self._limits.min_green,
                f"SWITCH → {best_name}: max green {self._limits.max_green} s reached on {cur_name}",
            )
        if scores[current] >= scores[best]:
            return PhaseCommand(
                "EXTEND",
                current,
                self.extend_step_sec,
                f"EXTEND {cur_name} +{self.extend_step_sec} s: {detail} on {best_name}",
            )
        return PhaseCommand(
            "SWITCH",
            best,
            self._limits.min_green,
            f"SWITCH → {best_name}: queue {q_best} veh vs {q_cur} on {cur_name} "
            f"(score {scores[best]:.1f} vs {scores[current]:.1f})",
        )

    def _phase_queue(self, state: JunctionState, phase: int) -> int:
        return sum(state.queues.get(a, 0) for a in self.junction.phases[phase].approaches)
