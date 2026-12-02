"""Emergency pre-emption: guard rules, controller decisions, detection and runner transitions."""

from __future__ import annotations

import queue
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from synchro.control.adaptive_controller import AdaptiveController
from synchro.control.controller_factory import ControllerFactory
from synchro.control.incident_manager import IncidentManager, IncidentMessage
from synchro.control.safety_guard import SafetyGuard
from synchro.domain.enums import ControlMode, DemandType
from synchro.domain.incidents import EmergencyVehicle
from synchro.domain.value_objects import (
    EmergencyAlert,
    JunctionState,
    PhaseCommand,
    ScenarioSpec,
    ScoreWeights,
    SignalAhead,
    TimingLimits,
)
from synchro.ids import EdgeId, IncidentId, RunId, TlsId, VehicleId
from synchro.runtime.simulation_runner import RunRequest, SimulationRunner
from tests.fakes.fake_simulator import FakeSimulator, make_junction, make_network
from tests.fakes.signal_trace import assert_always_cleared, stages

LIMITS = TimingLimits()
GUARD = SafetyGuard(LIMITS)
C = TlsId("C")
TWO_PHASE = make_junction()
WALKING = make_junction(
    "C", (("E–W", ("E", "W"), 40), ("N–S", ("N", "S"), 40), ("WALK", ("P",), 15))
)
# link index -> arm, as in make_junction (sorted arm ids)
ARM_INDEX = {"E": 0, "N": 1, "S": 2, "W": 3}


def state(phase: int, elapsed: float, walk: int | None = None, phases: int = 2) -> JunctionState:
    return JunctionState(C, {}, {}, {}, phase, elapsed, phases, walk_phase=walk)


def emergency(action: str, target: int) -> PhaseCommand:
    return PhaseCommand(action, target, 5, "EMERGENCY PRE-EMPT", emergency=True)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------------- the guard
@pytest.mark.parametrize("elapsed", [0.0, 3.0, 9.0, 20.0])
def test_emergency_cuts_min_green_but_not_clearance(elapsed: float) -> None:
    out = GUARD.enforce(emergency("SWITCH", 1), state(0, elapsed))
    assert (out.action, out.target_phase, out.yellow_sec, out.all_red_sec) == ("SWITCH", 1, 3, 2)
    assert out.emergency


def test_pedestrians_get_their_clearance_before_an_emergency_green() -> None:
    out = GUARD.enforce(emergency("SWITCH", 0), state(2, 1.0, walk=2, phases=3))
    assert out.yellow_sec + out.all_red_sec == LIMITS.ped_clearance == 8
    # leaving a vehicle phase needs only the normal 3 + 2
    out = GUARD.enforce(emergency("SWITCH", 1), state(0, 20.0, walk=2, phases=3))
    assert (out.yellow_sec, out.all_red_sec) == (3, 2)


@pytest.mark.parametrize(
    ("elapsed", "action", "duration"),
    [(60.0, "EXTEND", 5), (88.0, "EXTEND", 2), (89.0, "EXTEND", 1), (90.0, "SWITCH", 10)],
)
def test_emergency_green_may_exceed_max_by_30_s(elapsed: float, action: str, duration: int) -> None:
    out = GUARD.enforce(emergency("EXTEND", 0), state(0, elapsed))
    assert (out.action, out.duration_sec) == (action, duration)
    if action == "SWITCH":
        assert "max green 90 s" in out.reason and (out.yellow_sec, out.all_red_sec) == (3, 2)


def test_pedestrian_rule_is_suspended_while_preempting() -> None:
    waiting = JunctionState(C, {}, {}, {}, 0, 20.0, 3, walk_phase=2, walk_wait_sec=200.0)
    assert GUARD.enforce(emergency("EXTEND", 0), waiting).target_phase == 0


# ------------------------------------------------------------------------------ the controller
class Alarm:
    """An incident view with one ambulance on a fixed arm."""

    def __init__(self, approach: str | None, distance: float = 42.0) -> None:
        self.approach = approach
        self.distance = distance

    def get_capacity_factors(self, tls_id: TlsId) -> dict[str, float]:
        return {}

    def emergency_approach(self, tls_id: TlsId) -> str | None:
        return self.approach

    def emergency_alert(self, tls_id: TlsId) -> EmergencyAlert | None:
        if self.approach is None:
            return None
        return EmergencyAlert(VehicleId("amb"), self.approach, self.distance)

    def notes(self, tls_id: TlsId) -> tuple[str, ...]:
        return ()


def controller(approach: str | None) -> AdaptiveController:
    return AdaptiveController(TWO_PHASE, GUARD, LIMITS, ScoreWeights(), incidents=Alarm(approach))


def test_switches_to_the_ambulance_arm_with_a_readable_reason() -> None:
    cmd = controller("N").decide(state(0, 4.0), 0)
    assert (cmd.action, cmd.target_phase) == ("SWITCH", 1)
    assert (cmd.yellow_sec, cmd.all_red_sec) == (3, 2)
    assert cmd.reason == (
        "EMERGENCY PRE-EMPT: pre-empted for ambulance on Arm N, 42 m away; switching to N–S"
    )


def test_holds_the_ambulance_green() -> None:
    cmd = controller("E").decide(state(0, 75.0), 0)
    assert (cmd.action, cmd.target_phase) == ("EXTEND", 0)
    assert cmd.reason.endswith("holding green")


def test_without_an_ambulance_normal_control_applies() -> None:
    c = controller(None)
    assert c.emergency_phase(state(0, 20.0)) is None
    assert c.redirect_clearance(state(0, 0.0)) is None
    assert "EMERGENCY" not in c.decide(state(0, 20.0), 0).reason


def test_fixed_timer_ignores_ambulances() -> None:
    fixed = ControllerFactory(LIMITS, ScoreWeights()).create(
        ControlMode.FIXED_TIMER, TWO_PHASE, incidents=Alarm("N")
    )
    assert fixed.emergency_phase(state(0, 20.0)) is None


# --------------------------------------------------------------------------------- detection
def detect(signal: SignalAhead | None) -> IncidentManager:
    network = make_network(TWO_PHASE)
    sim = FakeSimulator(signal_script=lambda vid, t: signal)
    m = IncidentManager(network, scenario_duration_sec=600)
    q: queue.Queue[IncidentMessage] = queue.Queue()
    q.put(EmergencyVehicle(incident_id=IncidentId(1), target_edge_id=EdgeId("w_in")))
    m.apply_pending(q, sim, 0.0)
    m.maintain(1.0, sim, ())
    return m


def test_detects_within_150_m() -> None:
    m = detect(SignalAhead(C, ARM_INDEX["N"], 150.0))
    assert m.emergency_approach(C) == "N"
    alert = m.emergency_alert(C)
    assert alert is not None and alert.distance_m == 150.0


@pytest.mark.parametrize(
    "signal",
    [
        SignalAhead(C, ARM_INDEX["N"], 150.5),  # too far
        SignalAhead(TlsId("other"), 0, 10.0),  # not one of ours
        SignalAhead(C, 99, 10.0),  # unknown link
        None,  # not driving yet, or past the last signal
    ],
)
def test_no_alert_otherwise(signal: SignalAhead | None) -> None:
    assert detect(signal).emergency_approach(C) is None


# ----------------------------------------------------------------------------------- the runner
Script = Callable[[VehicleId, float], SignalAhead | None]


def ambulance_between(arm: str, start: float, end: float) -> Script:
    def script(vid: VehicleId, t: float) -> SignalAhead | None:
        return SignalAhead(C, ARM_INDEX[arm], 100.0) if start <= t < end else None

    return script


def run(
    sim: FakeSimulator,
    duration: int = 200,
    junction_phases: Sequence[tuple[str, tuple[str, ...], int]] | None = None,
) -> tuple[SimulationRunner, FakeSimulator]:
    junction = TWO_PHASE if junction_phases is None else make_junction("C", junction_phases)
    scenario = ScenarioSpec("e", "fake", DemandType.ROUTINE, duration, 1)
    incident = EmergencyVehicle(
        incident_id=IncidentId(1), target_edge_id=EdgeId("w_in"), duration_sec=duration
    )
    runner = SimulationRunner(
        RunRequest(RunId(1), scenario, ControlMode.ADAPTIVE, incidents=(incident,)),
        make_network(junction),
        [Path("x.rou.xml")],
        sim,
        ControllerFactory(LIMITS, ScoreWeights()),
        LIMITS,
    )
    runner.execute()
    return runner, sim


def greens(sim: FakeSimulator, junction_phases: int = 0) -> list[tuple[float, int]]:
    return [(t, p) for t, p, kind in stages(sim, TWO_PHASE) if kind == "G"]


def test_ambulance_gets_green_and_normal_control_returns() -> None:
    # heavy E-W traffic keeps E-W green until an ambulance appears on N at t=23
    sim = FakeSimulator(
        rates={C: {"E": 0.4, "W": 0.4}}, signal_script=ambulance_between("N", 23, 70)
    )
    runner, sim = run(sim)
    assert_always_cleared(sim, TWO_PHASE)
    switch = next(d for d in runner.collector.decisions if "EMERGENCY" in d.reason)
    assert switch.sim_time_sec == 23  # decided at once, not at the next 5 s decision time
    assert (28.0, 1) in greens(sim)  # after 3 s yellow + 2 s all-red
    # held until it passed, then back to the busy road
    first_after = next(t for t, p in greens(sim) if t > 28 and p == 0)
    assert 70 <= first_after <= 90


def test_clearance_in_progress_is_finished_then_redirected() -> None:
    # The fixed demand makes the controller switch E-W -> N-S; an ambulance on E appears during
    # that switch's yellow. Yellow and all-red complete, then E-W gets the green back.
    sim = FakeSimulator(rates={C: {"N": 0.3, "S": 0.3}})
    runner, sim = run(sim, duration=60)
    yellow_at = next(t for t, p, kind in stages(sim, TWO_PHASE) if kind == "Y")
    sim = FakeSimulator(
        rates={C: {"N": 0.3, "S": 0.3}},
        signal_script=ambulance_between("E", yellow_at + 1, yellow_at + 30),
    )
    runner, sim = run(sim, duration=80)
    assert_always_cleared(sim, TWO_PHASE)
    next_green = next((t, p) for t, p in greens(sim) if t > yellow_at)
    assert next_green == (yellow_at + 5, 0)
    assert any("after clearance" in d.reason for d in runner.collector.decisions)


@pytest.mark.parametrize("offset", [1, 2, 3, 4, 6])
def test_leaving_walk_for_an_ambulance_gives_pedestrians_8_s(offset: int) -> None:
    phases = (("E–W", ("E", "W"), 40), ("N–S", ("N", "S"), 40), ("WALK", ("P",), 15))
    junction = make_junction("C", phases)
    walkers = {C: [1.0]}
    _, dry = run(FakeSimulator(ped_arrivals=walkers), duration=60, junction_phases=phases)
    walk_green = next(t for t, p, k in stages(dry, junction) if p == 2 and k == "G")
    sim = FakeSimulator(
        ped_arrivals=walkers,
        signal_script=ambulance_between("E", walk_green + offset, walk_green + 40),
    )
    _, sim = run(sim, duration=90, junction_phases=phases)
    assert_always_cleared(sim, junction)
    seq = stages(sim, junction)
    i = next(i for i, (t, p, k) in enumerate(seq) if p == 2 and k == "Y" and t >= walk_green)
    following = next((t, p) for t, p, k in seq[i:] if k == "G")
    assert following[1] == 0
    assert following[0] - seq[i][0] >= LIMITS.ped_clearance


def test_ambulance_just_before_walk_starts_postpones_walk() -> None:
    phases = (("E–W", ("E", "W"), 40), ("N–S", ("N", "S"), 40), ("WALK", ("P",), 15))
    junction = make_junction("C", phases)
    walkers = {C: [1.0]}
    _, dry = run(FakeSimulator(ped_arrivals=walkers), duration=60, junction_phases=phases)
    walk_green = next(t for t, p, k in stages(dry, junction) if p == 2 and k == "G")
    sim = FakeSimulator(
        ped_arrivals=walkers,
        signal_script=ambulance_between("E", walk_green, walk_green + 20),
    )
    _, sim = run(sim, duration=90, junction_phases=phases)
    assert_always_cleared(sim, junction)
    seq = stages(sim, junction)
    assert (walk_green, 0, "G") in seq  # the ambulance's phase instead of WALK
    assert any(p == 2 and k == "G" for t, p, k in seq if t > walk_green + 20)  # WALK later


def test_walk_already_clearing_towards_the_ambulance_still_gets_8_s() -> None:
    phases = (("E–W", ("E", "W"), 40), ("N–S", ("N", "S"), 40), ("WALK", ("P",), 15))
    junction = make_junction("C", phases)
    walkers = {C: [1.0]}
    busy = {C: {"E": 0.3}}  # so that WALK normally hands over to E–W
    _, dry = run(
        FakeSimulator(rates=busy, ped_arrivals=walkers), duration=90, junction_phases=phases
    )
    walk_yellow = next(t for t, p, k in stages(dry, junction) if p == 2 and k == "Y")
    assert next(p for t, p, k in stages(dry, junction) if k == "G" and t > walk_yellow) == 0
    sim = FakeSimulator(
        rates=busy,
        ped_arrivals=walkers,
        signal_script=ambulance_between("E", walk_yellow + 1, walk_yellow + 30),
    )
    _, sim = run(sim, duration=90, junction_phases=phases)
    assert_always_cleared(sim, junction)
    green = next(t for t, p, k in stages(sim, junction) if p == 0 and k == "G" and t > walk_yellow)
    assert green - walk_yellow >= LIMITS.ped_clearance
