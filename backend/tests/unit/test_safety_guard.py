"""SafetyGuard: boundary values around min green (9/10/11 s) and max green (59/60/61 s)."""

from __future__ import annotations

import pytest

from synchro.control.safety_guard import SafetyGuard
from synchro.domain.value_objects import JunctionState, PhaseCommand, TimingLimits
from synchro.ids import TlsId

GUARD = SafetyGuard.with_defaults()


def state(elapsed: float, phase: int = 0, phases: int = 2) -> JunctionState:
    return JunctionState(TlsId("C"), {}, {}, {}, phase, elapsed, phases)


SWITCH = PhaseCommand("SWITCH", 1, 10, "side road queue 14 veh vs 3")
EXTEND = PhaseCommand("EXTEND", 0, 5, "main road still busiest")


@pytest.mark.parametrize(
    ("elapsed", "expected"),
    [(9.0, "HOLD"), (9.99, "HOLD"), (10.0, "SWITCH"), (11.0, "SWITCH")],
)
def test_switch_needs_min_green(elapsed: float, expected: str) -> None:
    out = GUARD.enforce(SWITCH, state(elapsed))
    assert out.action == expected


def test_early_switch_holds_until_min_green() -> None:
    out = GUARD.enforce(SWITCH, state(7.4))
    assert out == PhaseCommand(
        "HOLD", 0, 3, "HOLD: min green 10 s not reached (7 s); wanted side road queue 14 veh vs 3"
    )


def test_switch_is_padded_with_yellow_and_all_red() -> None:
    out = GUARD.enforce(SWITCH, state(25.0))
    assert (out.action, out.target_phase, out.yellow_sec, out.all_red_sec) == ("SWITCH", 1, 3, 2)
    assert out.reason == SWITCH.reason


@pytest.mark.parametrize(
    ("elapsed", "action", "duration"),
    [(55.0, "EXTEND", 5), (58.5, "EXTEND", 1), (59.0, "EXTEND", 1), (60.0, "SWITCH", 10)],
)
def test_extend_is_capped_at_max_green(elapsed: float, action: str, duration: int) -> None:
    out = GUARD.enforce(EXTEND, state(elapsed))
    assert (out.action, out.duration_sec) == (action, duration)


@pytest.mark.parametrize("elapsed", [60.0, 61.0, 90.0])
def test_max_green_forces_switch_to_next_phase(elapsed: float) -> None:
    out = GUARD.enforce(EXTEND, state(elapsed, phase=1, phases=3))
    assert out.action == "SWITCH"
    assert out.target_phase == 2
    assert (out.yellow_sec, out.all_red_sec) == (3, 2)
    assert "max green 60 s" in out.reason


def test_hold_is_capped_too() -> None:
    out = GUARD.enforce(PhaseCommand("HOLD", 0, 5, "fixed plan"), state(57.0))
    assert (out.action, out.duration_sec) == ("HOLD", 3)


def test_switch_to_current_phase_is_an_extension() -> None:
    out = GUARD.enforce(PhaseCommand("SWITCH", 0, 10, "same"), state(20.0))
    assert (out.action, out.target_phase) == ("EXTEND", 0)


def test_invalid_switch_target_is_held() -> None:
    out = GUARD.enforce(PhaseCommand("SWITCH", 7, 10, "bad"), state(20.0))
    assert out.action == "HOLD"


def test_switch_green_is_clamped() -> None:
    out = GUARD.enforce(PhaseCommand("SWITCH", 1, 500, "long"), state(20.0))
    assert out.duration_sec == 60


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(9.4, 10), (10.4, 10), (10.6, 11), (59.6, 60), (75.0, 60), (-3.0, 10)],
)
def test_narrowing_to_whole_seconds(seconds: float, expected: int) -> None:
    result = SafetyGuard.to_whole_seconds(seconds, 10, 60)
    assert result == expected
    assert type(result) is int


def test_custom_limits_are_used() -> None:
    guard = SafetyGuard(TimingLimits(min_green=15, max_green=45, yellow=4, all_red=1))
    assert guard.enforce(SWITCH, state(14.0)).action == "HOLD"
    out = guard.enforce(SWITCH, state(15.0))
    assert (out.yellow_sec, out.all_red_sec) == (4, 1)
    assert guard.enforce(EXTEND, state(45.0)).action == "SWITCH"
    assert (guard.min_green_sec, guard.max_green_sec) == (15, 45)
    assert (guard.yellow_sec, guard.all_red_sec) == (4, 1)
