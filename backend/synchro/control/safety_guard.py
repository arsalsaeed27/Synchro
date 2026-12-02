"""SafetyGuard: the timing rules every controller decision passes through (SIMULATION.md §4 step 7).

- a SWITCH before ``min_green`` (10 s) of green becomes a HOLD;
- every SWITCH is padded with yellow (3 s) + all-red (2 s);
- green never exceeds ``max_green`` (60 s): an EXTEND/HOLD is shortened to end at 60 s, and at 60 s
  it becomes a forced SWITCH to the next phase.
"""

from __future__ import annotations

import dataclasses
import math

from synchro.domain.value_objects import (
    JunctionState,
    PhaseAction,
    PhaseCommand,
    TimingLimits,
)


class SafetyGuard:
    """Stateless rules: the only data is the immutable TimingLimits."""

    def __init__(self, limits: TimingLimits) -> None:
        self._limits = limits

    @classmethod
    def with_defaults(cls) -> SafetyGuard:
        """A guard with the default limits (10/60 s green, 3 s yellow, 2 s all-red).

        SC: static binding — a @classmethod is bound to the class, resolved without an instance
        (Java: a static factory method).
        """
        return cls(TimingLimits())

    @property
    def min_green_sec(self) -> int:
        """Shortest green a phase may get before it can be switched away."""
        return self._limits.min_green

    @property
    def max_green_sec(self) -> int:
        """Longest green a phase may get."""
        return self._limits.max_green

    @property
    def yellow_sec(self) -> int:
        """Yellow before every switch."""
        return self._limits.yellow

    @property
    def all_red_sec(self) -> int:
        """All-red after the yellow of every switch."""
        return self._limits.all_red

    @staticmethod
    def to_whole_seconds(seconds: float, lowest: int, highest: int) -> int:
        """Convert fractional seconds to whole seconds inside ``[lowest, highest]``.

        SC: narrowing conversion — float to int loses the fraction, so it is done explicitly with
        round() and then clamped. Java's (int) cast would silently truncate 9.9 to 9 and never clamp.
        SC: static binding — a @staticmethod has no self/cls; the call is fixed at compile time.
        """
        return max(lowest, min(highest, int(round(seconds))))

    def enforce(self, cmd: PhaseCommand, state: JunctionState) -> PhaseCommand:
        """Return ``cmd`` made safe for ``state``."""
        # SC: types of variables — cmd/state are parameters (bound per call, like Java method
        # parameters); lim/elapsed/current are locals; self._limits is an instance variable.
        lim = self._limits
        elapsed = state.elapsed_green_sec
        current = state.current_phase

        if cmd.action == "SWITCH" and cmd.target_phase != current:
            if not 0 <= cmd.target_phase < state.phase_count:
                return self._hold(state, 1, f"HOLD: invalid SWITCH target {cmd.target_phase}")
            if elapsed < lim.min_green:
                wait = math.ceil(lim.min_green - elapsed)
                return self._hold(
                    state,
                    wait,
                    f"HOLD: min green {lim.min_green} s not reached ({elapsed:.0f} s); "
                    f"wanted {cmd.reason}",
                )
            return self._switch(cmd.target_phase, cmd.duration_sec, cmd.reason)

        # EXTEND / HOLD (a SWITCH to the phase already green is treated as an extension)
        remaining = lim.max_green - elapsed
        if remaining < 1:
            target = (current + 1) % state.phase_count
            return self._switch(
                target,
                lim.min_green,
                f"FORCED SWITCH → phase {target}: max green {lim.max_green} s reached",
            )
        duration = self.to_whole_seconds(cmd.duration_sec, 1, math.floor(remaining))
        action: PhaseAction = "HOLD" if cmd.action == "HOLD" else "EXTEND"
        return dataclasses.replace(
            cmd,
            action=action,
            target_phase=current,
            duration_sec=duration,
            yellow_sec=0,
            all_red_sec=0,
        )

    def _switch(self, target: int, green_sec: float, reason: str) -> PhaseCommand:
        lim = self._limits
        return PhaseCommand(
            action="SWITCH",
            target_phase=target,
            duration_sec=self.to_whole_seconds(green_sec, lim.min_green, lim.max_green),
            reason=reason,
            yellow_sec=lim.yellow,
            all_red_sec=lim.all_red,
        )

    @staticmethod
    def _hold(state: JunctionState, seconds: int, reason: str) -> PhaseCommand:
        return PhaseCommand("HOLD", state.current_phase, max(1, seconds), reason)
