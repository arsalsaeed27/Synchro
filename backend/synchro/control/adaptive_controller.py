"""AdaptiveController: demand-responsive signal timing (SIMULATION.md §4, F1).

Every decision interval, for one junction:
1. read the JunctionState (E2 queue + mean waiting time, E1 arrivals since the last decision);
2. [M2] if an emergency vehicle approaches, pre-empt (``preempt``) and skip the rest;
3. capacity factors ``cf_a`` from the incident view (1.0 normal);
4. score each phase: ``Σ_{a ∈ p} cf_a · (w_q·queue_a + w_w·wait_a/10 + w_r·arrivals_a)``;
5. ``CoordinatedController`` overrides the hooks to apply the spillback guard and green wave;
6. if the current phase is still best and green < max green → EXTEND, else SWITCH to the best other;
7. SafetyGuard makes the command safe (min/max green, yellow + all-red padding).
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from types import MappingProxyType
from typing import ClassVar, Final

from synchro.control.safety_guard import SafetyGuard
from synchro.control.signal_controller import (
    IncidentView,
    NoIncidents,
    SignalController,
)
from synchro.domain.enums import ControlMode
from synchro.domain.network_spec import JunctionSpec
from synchro.domain.value_objects import (
    JunctionState,
    PhaseCommand,
    ScoreWeights,
    TimingLimits,
)
from synchro.ids import TlsId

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
    ) -> None:
        super().__init__(junction)
        self._guard = guard
        self._limits = limits
        self.extend_step_sec = limits.extend_step
        self.weights = weights
        self._incidents: IncidentView = incidents if incidents is not None else NoIncidents()
        # SC: types of variables — instance variable read by the debug downcast (runtime/debug.py).
        self.last_scores: Mapping[int, float] = MappingProxyType({})

    def decide(self, state: JunctionState, t: int) -> PhaseCommand:
        """Steps 2–7 of the adaptive algorithm."""
        del t  # decisions depend only on the state; t is part of the interface for other modes
        emergency = self._incidents.emergency_approach(state.tls_id)
        if emergency is not None:
            return self.preempt(emergency, state)
        capacity = self._incidents.get_capacity_factors(state.tls_id)
        spill = self._approach_factors()
        factors = {
            a.id: capacity.get(a.id, 1.0) * spill.get(a.id, 1.0) for a in self.junction.approaches
        }
        scores = self._adjust_scores(self._score_phases(state, factors))
        self.last_scores = MappingProxyType(dict(scores))
        cmd = self._choose(state, scores, self._blocked_phases(state))
        notes = self._explain(cmd, state)
        if notes:
            cmd = dataclasses.replace(cmd, reason=f"{cmd.reason} [{'; '.join(notes)}]")
        return self._guard.enforce(cmd, state)

    def preempt(self, approach: str, state: JunctionState) -> PhaseCommand:
        """Emergency pre-emption for ``approach`` (SIMULATION.md §7).

        If its phase is green, extend it; otherwise switch to it at once. Either way SafetyGuard
        has the last word, so yellow and all-red are never skipped.
        """
        return self._guard.enforce(self._preemption(approach, state), state)

    def _preemption(self, approach: str, state: JunctionState) -> PhaseCommand:
        target = self.junction.phase_serving(approach)
        why = self._why_preempt(approach, state.tls_id)
        if target == state.current_phase:
            return PhaseCommand(
                "EXTEND", target, self.extend_step_sec, f"{why}; holding green", emergency=True
            )
        return PhaseCommand(
            "SWITCH",
            target,
            self._limits.min_green,
            f"{why}; switching to {self.phase_name(target)}",
            emergency=True,
        )

    def _why_preempt(self, approach: str, tls_id: TlsId) -> str:
        alert = self._incidents.emergency_alert(tls_id)
        distance = f", {alert.distance_m:.0f} m away" if alert is not None else ""
        return f"EMERGENCY PRE-EMPT: pre-empted for ambulance on Arm {approach}{distance}"

    def emergency_phase(self, state: JunctionState) -> int | None:
        """The phase serving an approaching emergency vehicle."""
        approach = self._incidents.emergency_approach(state.tls_id)
        return None if approach is None else self.junction.phase_serving(approach)

    def redirect_clearance(self, state: JunctionState) -> PhaseCommand | None:
        """Retarget a transition already running: its clearance completes, then the ambulance.

        ``state.current_phase`` is the phase being cleared. The ambulance's phase may be that very
        phase; it then gets its green back after the yellow and all-red have run in full.
        """
        approach = self._incidents.emergency_approach(state.tls_id)
        if approach is None:
            return None
        target = self.junction.phase_serving(approach)
        cmd = PhaseCommand(
            "SWITCH",
            target,
            self._limits.min_green,
            f"{self._why_preempt(approach, state.tls_id)}; "
            f"{self.phase_name(target)} next, after clearance",
            emergency=True,
        )
        return self._guard.pad_emergency(cmd, state.current_phase, state.walk_phase)

    # --------------------------------------------------- extension points (CoordinatedController)
    def _approach_factors(self) -> Mapping[str, float]:
        """Extra per-approach score factors; none without coordination."""
        return {}

    def _adjust_scores(self, scores: Mapping[int, float]) -> Mapping[int, float]:
        """Last change to the phase scores; none without coordination."""
        return scores

    def _blocked_phases(self, state: JunctionState) -> frozenset[int]:
        """Phases that must not be given more green; none without coordination."""
        del state
        return frozenset()

    def _explain(self, cmd: PhaseCommand, state: JunctionState) -> tuple[str, ...]:
        """Extra notes for the decision reason (active incidents)."""
        del cmd
        return tuple(self._incidents.notes(state.tls_id))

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

    def _choose(
        self, state: JunctionState, scores: Mapping[int, float], blocked: frozenset[int]
    ) -> PhaseCommand:
        current = state.current_phase
        others = [p for p in scores if p != current and p not in blocked]
        if current in blocked:
            relief = [p for p in others if self._phase_demand(state, p) > 0]
            if relief:
                target = max(relief, key=lambda p: (scores[p], -p))
                return PhaseCommand(
                    "SWITCH",
                    target,
                    self._limits.min_green,
                    f"SWITCH → {self.phase_name(target)}: SPILLBACK GUARD, "
                    f"{self.phase_name(current)} would feed a full road",
                )
        if not others:
            if state.elapsed_green_sec >= self._limits.max_green:
                others = [p for p in scores if p != current]
            if not others:
                return PhaseCommand(
                    "HOLD",
                    current,
                    self.extend_step_sec,
                    f"HOLD {self.phase_name(current)}: no other phase may take the green",
                )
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

    def _demand(self, state: JunctionState, approach_id: str) -> int:
        """Vehicles (or pedestrians) wanting this arm now."""
        return state.queues.get(approach_id, 0) + state.arrivals.get(approach_id, 0)

    def _phase_demand(self, state: JunctionState, phase: int) -> int:
        return sum(self._demand(state, a) for a in self.junction.phases[phase].approaches)

    def _phase_queue(self, state: JunctionState, phase: int) -> int:
        return sum(state.queues.get(a, 0) for a in self.junction.phases[phase].approaches)
