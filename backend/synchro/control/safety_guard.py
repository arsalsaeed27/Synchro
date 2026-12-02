"""SafetyGuard: the timing rules every controller decision passes through (SIMULATION.md §4 step 7).

- a SWITCH before ``min_green`` (10 s) of green becomes a HOLD;
- every SWITCH is padded with yellow (3 s) + all-red (2 s);
- green never exceeds ``max_green`` (60 s): an EXTEND/HOLD is shortened to end at 60 s, and at 60 s
  it becomes a forced SWITCH to the next phase;
- pedestrian max wait (``ped_max_wait``, 60 s), when ``pedestrian_priority`` is on: WALK starts at
  most ``ped_max_wait`` + clearance after a pedestrian began waiting.

How the pedestrian bound is kept: switching away to another phase costs clearance (5 s) plus min
green (10 s) before WALK could be requested again, so the guard looks ahead:
  * wait >= 60 s: switch to WALK (as soon as min green allows);
  * a SWITCH elsewhere that would push the wait past 60 s is redirected to WALK now;
  * an EXTEND/HOLD is shortened so that the next decision comes no later than the 60 s mark.

Emergency pre-emption (``cmd.emergency``, SIMULATION.md §7) relaxes two rules and only two:
min green may be cut, and max green may be exceeded by ``preempt_extension`` (30 s). Yellow and
all-red are never skipped, and leaving a pedestrian phase gets at least ``ped_clearance``. The
pedestrian max-wait rule is suspended while pre-empting: the ambulance has priority.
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
    """Stateless rules: the only data is the immutable TimingLimits and the rule switch."""

    def __init__(self, limits: TimingLimits, *, pedestrian_priority: bool = True) -> None:
        self._limits = limits
        self.pedestrian_priority = pedestrian_priority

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
        walk = None if cmd.emergency else self._waiting_walk_phase(state)
        if walk is not None:
            cmd = self._demand_walk(cmd, state, walk)
        safe = self._enforce_green_limits(cmd, state)
        return safe if walk is None else self._protect_walk(safe, state, walk)

    # ---------------------------------------------------------------- pedestrian max wait
    def _waiting_walk_phase(self, state: JunctionState) -> int | None:
        """The WALK phase if the rule applies now: rule on, pedestrians waiting, not yet green."""
        walk = state.walk_phase
        if not self.pedestrian_priority or walk is None or state.current_phase == walk:
            return None
        return walk if state.walk_wait_sec > 0 else None

    def _demand_walk(self, cmd: PhaseCommand, state: JunctionState, walk: int) -> PhaseCommand:
        """Once a pedestrian has waited ``ped_max_wait``, the decision is WALK."""
        if state.walk_wait_sec < self._limits.ped_max_wait:
            return cmd
        return PhaseCommand(
            "SWITCH",
            walk,
            self._limits.min_green,
            f"SWITCH → WALK: pedestrians waiting {state.walk_wait_sec:.0f} s "
            f"(max {self._limits.ped_max_wait} s)",
        )

    def _protect_walk(self, cmd: PhaseCommand, state: JunctionState, walk: int) -> PhaseCommand:
        """Stop a safe command from making the pedestrians overshoot their maximum wait."""
        lim = self._limits
        slack = lim.ped_max_wait - state.walk_wait_sec
        if cmd.action == "SWITCH":
            if cmd.target_phase != walk and slack < lim.clearance + lim.min_green:
                return self._switch(
                    walk,
                    lim.min_green,
                    f"SWITCH → WALK: pedestrians waiting {state.walk_wait_sec:.0f} s would pass "
                    f"{lim.ped_max_wait} s if another phase went first; wanted {cmd.reason}",
                )
            return cmd
        # EXTEND / HOLD: look again no later than the moment the maximum wait is reached
        latest = max(1, math.floor(slack))
        return dataclasses.replace(cmd, duration_sec=min(cmd.duration_sec, latest))

    # ---------------------------------------------------------------- green limits
    def _enforce_green_limits(self, cmd: PhaseCommand, state: JunctionState) -> PhaseCommand:
        """Min green, max green and yellow + all-red padding."""
        # SC: types of variables — cmd/state are parameters (bound per call, like Java method
        # parameters); lim/elapsed/current are locals; self._limits is an instance variable.
        lim = self._limits
        elapsed = state.elapsed_green_sec
        current = state.current_phase

        if cmd.action == "SWITCH" and cmd.target_phase != current:
            if not 0 <= cmd.target_phase < state.phase_count:
                return self._hold(state, 1, f"HOLD: invalid SWITCH target {cmd.target_phase}")
            if cmd.emergency:
                return self.pad_emergency(cmd, current, state.walk_phase)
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
        ceiling = lim.max_green + (lim.preempt_extension if cmd.emergency else 0)
        remaining = ceiling - elapsed
        if remaining < 1:
            target = (current + 1) % state.phase_count
            return self._switch(
                target,
                lim.min_green,
                f"FORCED SWITCH → phase {target}: max green {ceiling} s reached",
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

    def emergency_clearance(self, from_phase: int, walk_phase: int | None) -> tuple[int, int]:
        """(yellow, all-red) for an emergency switch away from ``from_phase``."""
        lim = self._limits
        all_red = lim.all_red
        if walk_phase is not None and from_phase == walk_phase:
            all_red = max(all_red, lim.ped_clearance - lim.yellow)
        return lim.yellow, all_red

    def pad_emergency(
        self, cmd: PhaseCommand, from_phase: int, walk_phase: int | None
    ) -> PhaseCommand:
        """An emergency SWITCH with its mandatory clearance (min green does not apply)."""
        lim = self._limits
        yellow, all_red = self.emergency_clearance(from_phase, walk_phase)
        return PhaseCommand(
            action="SWITCH",
            target_phase=cmd.target_phase,
            duration_sec=self.to_whole_seconds(cmd.duration_sec, lim.min_green, lim.max_green),
            reason=cmd.reason,
            yellow_sec=yellow,
            all_red_sec=all_red,
            emergency=True,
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
