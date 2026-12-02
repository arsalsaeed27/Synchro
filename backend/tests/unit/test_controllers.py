"""FixedTimerController, AdaptiveController and ControllerFactory (no SUMO)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest

from synchro.control.adaptive_controller import AdaptiveController
from synchro.control.controller_factory import ControllerFactory
from synchro.control.coordinated_controller import CoordinatedController
from synchro.control.fixed_timer_controller import FixedTimerController
from synchro.control.safety_guard import SafetyGuard
from synchro.control.signal_controller import SignalController
from synchro.domain.enums import ControlMode
from synchro.domain.value_objects import JunctionState, NetworkState, ScoreWeights, TimingLimits
from synchro.ids import TlsId
from tests.fakes.fake_simulator import make_junction

LIMITS = TimingLimits()
GUARD = SafetyGuard(LIMITS)
JUNCTION = make_junction()
WALK_JUNCTION = make_junction(
    "J2", (("E–W", ("E", "W"), 40), ("N–S", ("N", "S"), 40), ("WALK", ("P",), 15))
)


def state(
    phase: int = 0,
    elapsed: float = 20.0,
    queues: Mapping[str, int] | None = None,
    waits: Mapping[str, float] | None = None,
    arrivals: Mapping[str, int] | None = None,
    phases: int = 2,
) -> JunctionState:
    return JunctionState(
        TlsId("C"), queues or {}, waits or {}, arrivals or {}, phase, elapsed, phases
    )


def adaptive(**kw: Any) -> AdaptiveController:
    return AdaptiveController(JUNCTION, GUARD, LIMITS, ScoreWeights(), **kw)


# ------------------------------------------------------------------------------- fixed timer
@pytest.mark.parametrize("elapsed", [5.0, 20.0, 39.0])
def test_fixed_holds_during_planned_green(elapsed: float) -> None:
    cmd = FixedTimerController(JUNCTION, GUARD, LIMITS).decide(state(elapsed=elapsed), 0)
    assert cmd.action == "HOLD"
    assert elapsed + cmd.duration_sec <= 40
    assert "fixed plan" in cmd.reason


def test_fixed_switches_at_40_s_with_padding() -> None:
    cmd = FixedTimerController(JUNCTION, GUARD, LIMITS).decide(state(phase=1, elapsed=40.0), 0)
    assert (cmd.action, cmd.target_phase, cmd.duration_sec) == ("SWITCH", 0, 40)
    assert (cmd.yellow_sec, cmd.all_red_sec) == (3, 2)
    assert cmd.reason == "SWITCH → E–W: fixed plan, N–S green 40 s done"


def test_fixed_ignores_demand() -> None:
    ctrl = FixedTimerController(JUNCTION, GUARD, LIMITS)
    busy = state(elapsed=20.0, queues={"N": 50, "S": 50})
    assert ctrl.decide(busy, 0).action == "HOLD"


def test_fixed_cycles_through_walk_phase() -> None:
    ctrl = FixedTimerController(WALK_JUNCTION, GUARD, LIMITS)
    cmd = ctrl.decide(state(phase=1, elapsed=40.0, phases=3), 0)
    assert (cmd.target_phase, cmd.duration_sec) == (2, 15)
    cmd = ctrl.decide(state(phase=2, elapsed=15.0, phases=3), 0)
    assert cmd.target_phase == 0
    assert ctrl.plan == (("E–W", 40), ("N–S", 40), ("WALK", 15))


# ------------------------------------------------------------------------------- adaptive
def test_adaptive_extends_while_current_phase_is_busiest() -> None:
    cmd = adaptive().decide(state(queues={"E": 6, "W": 4, "N": 2}), 0)
    assert (cmd.action, cmd.target_phase, cmd.duration_sec) == ("EXTEND", 0, 5)
    assert cmd.reason.startswith("EXTEND E–W +5 s: queue 10 veh vs 2")


def test_adaptive_switches_to_busier_phase() -> None:
    cmd = adaptive().decide(state(queues={"E": 1, "N": 9, "S": 5}), 0)
    assert (cmd.action, cmd.target_phase) == ("SWITCH", 1)
    assert (cmd.yellow_sec, cmd.all_red_sec) == (3, 2)
    assert cmd.reason == "SWITCH → N–S: queue 14 veh vs 1 on E–W (score 14.0 vs 1.0)"


def test_adaptive_switch_before_min_green_is_held() -> None:
    cmd = adaptive().decide(state(elapsed=5.0, queues={"N": 9}), 0)
    assert cmd.action == "HOLD"
    assert "min green" in cmd.reason


def test_adaptive_switches_at_max_green_even_if_busiest() -> None:
    cmd = adaptive().decide(state(elapsed=60.0, queues={"E": 30, "N": 1}), 0)
    assert (cmd.action, cmd.target_phase) == ("SWITCH", 1)
    assert "max green 60 s" in cmd.reason


def test_adaptive_ties_keep_current_green() -> None:
    cmd = adaptive().decide(state(queues={"E": 3, "N": 3}), 0)
    assert cmd.action == "EXTEND"


def test_adaptive_score_formula_and_widening() -> None:
    ctrl = adaptive()
    ctrl.decide(
        state(
            queues={"E": 2, "W": 1, "N": 4},
            waits={"E": 20.0, "N": 40.0},
            arrivals={"E": 5, "S": 1},
        ),
        0,
    )
    # E–W: 1.0*(2+1) + 0.5*20/10 + 0.8*5 = 8.0 ; N–S: 1.0*4 + 0.5*40/10 + 0.8*1 = 6.8
    assert dict(ctrl.last_scores) == pytest.approx({0: 8.0, 1: 6.8})
    assert all(isinstance(v, float) for v in ctrl.last_scores.values())


def test_adaptive_capacity_factors_scale_scores() -> None:
    class HalfCapacityNorth:
        def get_capacity_factors(self, tls_id: TlsId) -> Mapping[str, float]:
            return {"N": 0.05}

        def emergency_approach(self, tls_id: TlsId) -> str | None:
            return None

        def emergency_alert(self, tls_id: TlsId) -> None:
            return None

        def notes(self, tls_id: TlsId) -> tuple[str, ...]:
            return ()

    ctrl = adaptive(incidents=HalfCapacityNorth())
    cmd = ctrl.decide(state(queues={"E": 2, "N": 20}), 0)
    assert cmd.action == "EXTEND"  # 20 * 0.05 = 1 < 2
    assert ctrl.last_scores[1] == pytest.approx(1.0)


def test_adaptive_coordination_extension_point() -> None:
    seen: list[NetworkState] = []

    class BlockNorthSouth:
        def approach_factors(self, net: NetworkState) -> Mapping[str, float]:
            return {}

        def adjust_scores(
            self, scores: Mapping[int, float], net: NetworkState
        ) -> Mapping[int, float]:
            seen.append(net)
            return {p: (0.0 if p == 1 else s) for p, s in scores.items()}

        def spill_note(self, approach_id: str, net: NetworkState) -> str:
            return ""

        def wave_note(self, phase: int, net: NetworkState) -> str | None:
            return None

    ctrl = CoordinatedController(JUNCTION, GUARD, LIMITS, ScoreWeights(), BlockNorthSouth())
    net = NetworkState({"e_out": 0.95})
    ctrl.observe_network(net)
    cmd = ctrl.decide(state(queues={"E": 1, "N": 9}), 0)
    assert cmd.action == "EXTEND"
    assert seen == [net]


def test_adaptive_serves_waiting_pedestrians() -> None:
    ctrl = AdaptiveController(WALK_JUNCTION, GUARD, LIMITS, ScoreWeights())
    cmd = ctrl.decide(state(queues={"E": 1, "P": 8}, waits={"P": 30.0}, phases=3), 0)
    assert (cmd.action, cmd.target_phase) == ("SWITCH", 2)
    assert cmd.reason.startswith("SWITCH → WALK")


# ------------------------------------------------------------------------------- factory
@pytest.mark.parametrize(
    ("mode", "cls"),
    [(ControlMode.ADAPTIVE, AdaptiveController), (ControlMode.FIXED_TIMER, FixedTimerController)],
)
def test_factory_returns_base_type(mode: ControlMode, cls: type[SignalController]) -> None:
    controller: SignalController = ControllerFactory(LIMITS, ScoreWeights()).create(mode, JUNCTION)
    assert type(controller) is cls
    assert controller.mode is mode
    assert controller.junction is JUNCTION


def test_factory_from_settings(settings: Any) -> None:
    factory = ControllerFactory.from_settings(settings)
    assert isinstance(factory.create(ControlMode.ADAPTIVE, JUNCTION), AdaptiveController)
