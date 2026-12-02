"""Hypothesis properties of SafetyGuard (no emergency pre-emption exists before M2).

- a SWITCH never cuts a green shorter than 10 s;
- an EXTEND/HOLD never takes a green past 60 s;
- every SWITCH grants 10..60 s and is padded with yellow 3 s + all-red 2 s.
"""

from __future__ import annotations

from typing import get_args

from hypothesis import given
from hypothesis import strategies as st

from synchro.control.safety_guard import SafetyGuard
from synchro.domain.value_objects import JunctionState, PhaseAction, PhaseCommand
from synchro.ids import TlsId

GUARD = SafetyGuard.with_defaults()


@st.composite
def scenario(draw: st.DrawFn) -> tuple[PhaseCommand, JunctionState]:
    phases = draw(st.integers(min_value=2, max_value=4))
    current = draw(st.integers(min_value=0, max_value=phases - 1))
    elapsed = draw(st.floats(min_value=0, max_value=200, allow_nan=False))
    action: PhaseAction = draw(st.sampled_from(get_args(PhaseAction)))
    target = draw(st.integers(min_value=0, max_value=phases - 1))
    duration = draw(st.integers(min_value=0, max_value=300))
    cmd = PhaseCommand(action, target, duration, "property test")
    state = JunctionState(TlsId("C"), {}, {}, {}, current, elapsed, phases)
    return cmd, state


@given(scenario())
def test_green_never_shorter_than_min(case: tuple[PhaseCommand, JunctionState]) -> None:
    cmd, state = case
    out = GUARD.enforce(cmd, state)
    if out.action == "SWITCH":
        assert state.elapsed_green_sec >= GUARD.min_green_sec


@given(scenario())
def test_green_never_longer_than_max(case: tuple[PhaseCommand, JunctionState]) -> None:
    cmd, state = case
    out = GUARD.enforce(cmd, state)
    if out.action in ("EXTEND", "HOLD"):
        assert out.target_phase == state.current_phase
        assert out.duration_sec >= 1
        assert state.elapsed_green_sec + out.duration_sec <= GUARD.max_green_sec


@given(scenario())
def test_every_switch_is_padded(case: tuple[PhaseCommand, JunctionState]) -> None:
    cmd, state = case
    out = GUARD.enforce(cmd, state)
    if out.action == "SWITCH":
        assert (out.yellow_sec, out.all_red_sec) == (3, 2)
        assert GUARD.min_green_sec <= out.duration_sec <= GUARD.max_green_sec
        assert out.target_phase != state.current_phase
        assert 0 <= out.target_phase < state.phase_count
    else:
        assert (out.yellow_sec, out.all_red_sec) == (0, 0)
