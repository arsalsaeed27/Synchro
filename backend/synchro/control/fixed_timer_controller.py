"""FixedTimerController: today's pre-timed signals, the baseline adaptive control is compared with.

Each phase gets its plan green (40 s for vehicle phases), then yellow 3 s + all-red 2 s: a two-phase
junction runs a 90 s cycle. The padding comes from the same SafetyGuard the adaptive controller uses,
so the comparison is fair.
"""

from __future__ import annotations

from typing import ClassVar

from synchro.control.safety_guard import SafetyGuard
from synchro.control.signal_controller import SignalController
from synchro.domain.enums import ControlMode
from synchro.domain.network_spec import JunctionSpec
from synchro.domain.value_objects import JunctionState, PhaseCommand, TimingLimits


class FixedTimerController(SignalController):
    """Cycles through the junction's phases with their fixed green times."""

    mode: ClassVar[ControlMode] = ControlMode.FIXED_TIMER

    def __init__(self, junction: JunctionSpec, guard: SafetyGuard, limits: TimingLimits) -> None:
        super().__init__(junction)
        self._guard = guard
        self._limits = limits

    @property
    def plan(self) -> tuple[tuple[str, int], ...]:
        """(phase name, green seconds) in cycle order."""
        return tuple((p.name, p.fixed_green_sec) for p in self.junction.phases)

    def decide(self, state: JunctionState, t: int) -> PhaseCommand:
        """HOLD until the phase's planned green has elapsed, then SWITCH to the next phase."""
        del t  # a pre-timed plan only needs the elapsed green
        phase = self.junction.phases[state.current_phase]
        elapsed = state.elapsed_green_sec
        if elapsed >= phase.fixed_green_sec:
            nxt = (state.current_phase + 1) % self.junction.phase_count
            cmd = PhaseCommand(
                "SWITCH",
                nxt,
                self.junction.phases[nxt].fixed_green_sec,
                f"SWITCH → {self.phase_name(nxt)}: fixed plan, {phase.name} green "
                f"{phase.fixed_green_sec} s done",
            )
        else:
            remaining = phase.fixed_green_sec - elapsed
            cmd = PhaseCommand(
                "HOLD",
                state.current_phase,
                SafetyGuard.to_whole_seconds(
                    min(self._limits.decision_interval, remaining),
                    1,
                    phase.fixed_green_sec,
                ),
                f"HOLD {phase.name}: fixed plan {elapsed:.0f}/{phase.fixed_green_sec} s",
            )
        return self._guard.enforce(cmd, state)
