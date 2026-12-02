"""SafetyGuard pedestrian max-wait rule: boundaries 59/60/61 s and the look-ahead redirect."""

from __future__ import annotations

import pytest

from synchro.control.controller_factory import ControllerFactory
from synchro.control.safety_guard import SafetyGuard
from synchro.domain.enums import ControlMode
from synchro.domain.value_objects import JunctionState, PhaseCommand, ScoreWeights, TimingLimits
from synchro.errors import DomainValidationError
from synchro.ids import TlsId
from tests.fakes.fake_simulator import make_junction

LIMITS = TimingLimits()
GUARD = SafetyGuard(LIMITS)
WALK = 2
EXTEND = PhaseCommand("EXTEND", 0, 5, "main road busiest")
TO_SIDE = PhaseCommand("SWITCH", 1, 10, "side road busiest")


def state(wait: float, elapsed: float = 20.0, current: int = 0) -> JunctionState:
    return JunctionState(
        TlsId("J2"), {}, {}, {}, current, elapsed, 3, walk_phase=WALK, walk_wait_sec=wait
    )


def test_default_max_wait_is_60_s() -> None:
    assert LIMITS.ped_max_wait == 60


@pytest.mark.parametrize(
    ("wait", "action", "target", "duration"),
    [(59.0, "EXTEND", 0, 1), (60.0, "SWITCH", WALK, 10), (61.0, "SWITCH", WALK, 10)],
)
def test_boundary_59_60_61(wait: float, action: str, target: int, duration: int) -> None:
    out = GUARD.enforce(EXTEND, state(wait))
    assert (out.action, out.target_phase, out.duration_sec) == (action, target, duration)
    if action == "SWITCH":
        assert (out.yellow_sec, out.all_red_sec) == (3, 2)
        assert "pedestrians waiting" in out.reason and "max 60 s" in out.reason


@pytest.mark.parametrize(("wait", "target"), [(44.0, 1), (45.0, 1), (46.0, WALK), (59.0, WALK)])
def test_switch_elsewhere_is_redirected_when_walk_could_not_follow_in_time(
    wait: float, target: int
) -> None:
    # switching away now means WALK can be requested again at the earliest 5 + 10 = 15 s later
    out = GUARD.enforce(TO_SIDE, state(wait))
    assert (out.action, out.target_phase) == ("SWITCH", target)


@pytest.mark.parametrize(("wait", "duration"), [(50.0, 5), (57.0, 3), (59.0, 1), (59.7, 1)])
def test_extension_is_shortened_to_end_at_the_limit(wait: float, duration: int) -> None:
    assert GUARD.enforce(EXTEND, state(wait)).duration_sec == duration


def test_min_green_still_applies() -> None:
    out = GUARD.enforce(EXTEND, state(75.0, elapsed=5.0))
    assert out.action == "HOLD"
    assert out.duration_sec == 1  # look again at once: the pedestrians are overdue


def test_forced_max_green_switch_also_goes_to_walk() -> None:
    out = GUARD.enforce(EXTEND, state(50.0, elapsed=60.0))
    assert (out.action, out.target_phase) == ("SWITCH", WALK)


def test_nothing_changes_without_waiting_pedestrians() -> None:
    assert GUARD.enforce(TO_SIDE, state(0.0)).target_phase == 1


def test_nothing_changes_while_walk_is_green() -> None:
    out = GUARD.enforce(PhaseCommand("EXTEND", WALK, 5, "r"), state(90.0, current=WALK))
    assert (out.action, out.target_phase, out.duration_sec) == ("EXTEND", WALK, 5)


def test_rule_can_be_switched_off() -> None:
    off = SafetyGuard(LIMITS, pedestrian_priority=False)
    assert off.enforce(EXTEND, state(90.0)).action == "EXTEND"


def test_fixed_timer_baseline_keeps_its_plan() -> None:
    junction = make_junction(
        "J2", (("E–W", ("E", "W"), 40), ("N–S", ("N", "S"), 40), ("WALK", ("P",), 15))
    )
    factory = ControllerFactory(LIMITS, ScoreWeights())
    fixed = factory.create(ControlMode.FIXED_TIMER, junction)
    adaptive = factory.create(ControlMode.ADAPTIVE, junction)
    assert fixed.decide(state(70.0, elapsed=20.0), 0).action == "HOLD"
    assert adaptive.decide(state(70.0, elapsed=20.0), 0).target_phase == WALK


def test_max_wait_too_small_to_be_honoured_is_rejected() -> None:
    TimingLimits(ped_max_wait=20)  # clearance 5 + min green 10 + interval 5
    with pytest.raises(DomainValidationError, match="ped_max_wait"):
        TimingLimits(ped_max_wait=19)


def test_walk_phase_must_exist() -> None:
    with pytest.raises(DomainValidationError):
        JunctionState(TlsId("x"), {}, {}, {}, 0, 1.0, 2, walk_phase=2)
