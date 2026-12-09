"""CoordinationModule, CoordinatedController, platoon detection and the runner wiring."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from synchro.config import Settings
from synchro.control.adaptive_controller import AdaptiveController
from synchro.control.controller_factory import ControllerFactory
from synchro.control.coordinated_controller import CoordinatedController
from synchro.control.coordination_module import CoordinationModule
from synchro.control.safety_guard import SafetyGuard
from synchro.domain.enums import ControlMode, DemandType
from synchro.domain.network_spec import LinkSpec, NetworkSpec, load_network
from synchro.domain.value_objects import (
    JunctionState,
    NetworkState,
    PhaseCommand,
    PhaseDecisionLog,
    Platoon,
    ScenarioSpec,
    ScoreWeights,
    TimingLimits,
)
from synchro.errors import DomainValidationError, NotFoundError
from synchro.ids import RunId, TlsId
from synchro.runtime.simulation_runner import RunRequest, SimulationRunner
from synchro.sim.platoons import detect_platoon
from tests.fakes.fake_simulator import FakeSimulator, make_junction, make_network

J1, J2 = TlsId("J1"), TlsId("J2")
LIMITS = TimingLimits()
EB = "J1>J2:W"


def corridor() -> NetworkSpec:
    """J1 -> J2: J1's W arm goes straight into the link that arrives at J2 from the W."""
    junctions = []
    for tls in (J1, J2):
        j = make_junction(tls)
        approaches = tuple(
            (dataclasses.replace(a, through_links=(EB,)) if tls == J1 and a.id == "W" else a)
            for a in j.approaches
        )
        junctions.append(dataclasses.replace(j, approaches=approaches))
    link = LinkSpec(EB, J1, J2, "W", (), length_m=400.0, free_flow_sec=29.0, capacity_veh=100)
    return dataclasses.replace(make_network(*junctions), links=(link,))


def module() -> CoordinationModule:
    return CoordinationModule(corridor(), arrival_weight=0.8)


def state(tls: TlsId, phase: int, queues: dict[str, int], elapsed: float = 20.0) -> JunctionState:
    return JunctionState(tls, queues, {}, {}, phase, elapsed, 2)


def controller(tls: TlsId, m: CoordinationModule) -> CoordinatedController:
    c = ControllerFactory(LIMITS, ScoreWeights()).create(
        ControlMode.ADAPTIVE, corridor().junction(tls), coordination=m.for_junction(tls)
    )
    assert isinstance(c, CoordinatedController)
    return c


# ------------------------------------------------------------------------------- spillback
@pytest.mark.parametrize(
    ("occupancy", "factor"),
    [(0.0, 1.0), (0.85, 1.0), (0.88, 0.8), (0.925, 0.5), (1.0, 0.0), (1.3, 0.0)],
)
def test_spill_factor(occupancy: float, factor: float) -> None:
    assert CoordinationModule.spill_factor(occupancy) == pytest.approx(factor)


def test_only_the_approach_feeding_the_full_link_is_penalised() -> None:
    m = module()
    full = NetworkState({EB: 0.95})
    assert m.approach_factors(J1, full) == {"W": pytest.approx(1 / 3)}
    assert m.approach_factors(J2, full) == {}
    assert m.approach_factors(J1, NetworkState({EB: 0.5})) == {}


def test_threshold_is_validated() -> None:
    with pytest.raises(DomainValidationError):
        CoordinationModule(corridor(), arrival_weight=1.0, spillback_threshold=1.0)


def test_switches_away_from_a_phase_that_feeds_a_full_road() -> None:
    c = controller(J1, module())
    c.observe_network(NetworkState({EB: 0.97}))
    cmd = c.decide(state(J1, 0, {"W": 20, "N": 1}), 0)
    assert (cmd.action, cmd.target_phase) == ("SWITCH", 1)
    assert "SPILLBACK GUARD" in cmd.reason and "97% full" in cmd.reason


def test_does_not_switch_into_a_blocked_phase() -> None:
    c = controller(J1, module())
    c.observe_network(NetworkState({EB: 0.97}))
    cmd = c.decide(state(J1, 1, {"W": 30, "N": 1}), 0)  # N-S green, W queue large but blocked
    assert (cmd.action, cmd.target_phase) == ("HOLD", 1)


def test_holds_when_nobody_else_wants_the_green() -> None:
    c = controller(J1, module())
    c.observe_network(NetworkState({EB: 0.97}))
    cmd = c.decide(state(J1, 0, {"W": 20}), 0)
    assert cmd.target_phase == 0 and cmd.action in ("HOLD", "EXTEND")


def test_spillback_does_not_break_the_safety_guard() -> None:
    c = controller(J1, module())
    c.observe_network(NetworkState({EB: 0.97}))
    cmd = c.decide(state(J1, 0, {"W": 20, "N": 4}, elapsed=6.0), 0)
    assert cmd.action == "HOLD" and "min green" in cmd.reason


def test_without_spillback_the_busy_road_keeps_the_green() -> None:
    c = controller(J1, module())
    c.observe_network(NetworkState({EB: 0.5}))
    cmd = c.decide(state(J1, 0, {"W": 20, "N": 1}), 0)
    assert (cmd.action, cmd.target_phase) == ("EXTEND", 0)
    assert "SPILLBACK" not in cmd.reason


# ------------------------------------------------------------------------------ green wave
def test_offsets_are_link_travel_times() -> None:
    m = module()
    assert m.link_offset(EB) == 29.0
    assert (m.green_wave_offset(J1), m.green_wave_offset(J2)) == (0, 29)
    with pytest.raises(NotFoundError):
        m.link_offset("nope")


def test_synchro_town_offsets() -> None:
    town = load_network(Settings(_env_file=None).networks_dir, "synchro_town")
    m = CoordinationModule(town, arrival_weight=0.8)
    offsets = {t: m.green_wave_offset(TlsId(t)) for t in ("J1", "J2", "J3", "J4")}
    assert offsets["J1"] == 0
    assert 3 <= offsets["J2"] <= 12 and offsets["J3"] > offsets["J2"]  # 110 m apart
    assert offsets["J4"] > offsets["J2"]


def test_measured_platoon_wins_the_green_for_an_empty_arm() -> None:
    plain = AdaptiveController(corridor().junction(J2), SafetyGuard(LIMITS), LIMITS, ScoreWeights())
    waiting_side = state(J2, 1, {"N": 3})
    assert plain.decide(waiting_side, 0).target_phase == 1  # sees nothing on the W arm yet
    c = controller(J2, module())
    c.observe_network(NetworkState({EB: 0.1}, {EB: Platoon(6, 4.0)}))
    cmd = c.decide(waiting_side, 0)
    assert (cmd.action, cmd.target_phase) == ("SWITCH", 0)
    assert "GREEN WAVE: platoon of 6 from J1 in 4 s" in cmd.reason


def test_offset_schedule_expects_the_platoon() -> None:
    m = module()
    m.record_green(J1, 0, 100.0)  # J1's E-W phase (serving the W arm) turned green at t=100
    quiet = NetworkState({EB: 0.1}, time_sec=100.0)
    assert m.expected_platoons(J2, quiet) == {}  # 29 s away: not yet
    soon = NetworkState({EB: 0.1}, time_sec=122.0)
    expected = m.expected_platoons(J2, soon)[0]
    assert expected.eta_sec == pytest.approx(7.0)
    assert expected.size is None  # predicted from the offset, not measured
    assert m.adjust_scores(J2, {0: 5.0, 1: 5.0}, soon) == {0: pytest.approx(6.0), 1: 5.0}
    empty = NetworkState({EB: 0.0}, time_sec=122.0)
    assert m.expected_platoons(J2, empty) == {}  # an empty road has no platoon
    late = NetworkState({EB: 0.1}, time_sec=150.0)
    assert m.expected_platoons(J2, late) == {}


# ------------------------------------------------------------------------------- platoons
def test_detect_platoon() -> None:
    four = [(40.0, 10.0), (55.0, 10.0), (70.0, 10.0), (90.0, 10.0)]
    assert detect_platoon(four) == Platoon(4, 4.0)
    assert detect_platoon(four[:3]) is None  # only three
    assert detect_platoon([(d, 1.0) for d, _ in four]) is None  # crawling queue
    spread = [(40.0, 10.0), (75.0, 10.0), (110.0, 10.0), (150.0, 10.0)]
    assert detect_platoon(spread) is None  # span > 60 m
    assert detect_platoon([(d + 200, v) for d, v in four]) is None  # more than 10 s away


# ------------------------------------------------------------------------------ the runner
def test_runner_builds_coordination_only_when_wanted() -> None:
    def runner(mode: ControlMode, enabled: bool, net: NetworkSpec) -> SimulationRunner:
        scenario = ScenarioSpec(
            "c", "fake", DemandType.ROUTINE, 60, 1, coordination_enabled=enabled
        )
        return SimulationRunner(
            RunRequest(RunId(1), scenario, mode),
            net,
            [Path("x.rou.xml")],
            FakeSimulator(),
            ControllerFactory(LIMITS, ScoreWeights()),
            LIMITS,
        )

    assert runner(ControlMode.ADAPTIVE, True, corridor()).coordination is not None
    assert runner(ControlMode.ADAPTIVE, False, corridor()).coordination is None
    assert runner(ControlMode.FIXED_TIMER, True, corridor()).coordination is None
    single = make_network()
    assert runner(ControlMode.ADAPTIVE, True, single).coordination is None


def test_runner_feeds_network_state_to_the_controllers() -> None:
    sim = FakeSimulator(
        rates={J1: {"W": 0.3, "N": 0.1}, J2: {"N": 0.1}},
        network_script=lambda t: NetworkState({EB: 0.99}, time_sec=t),
    )
    scenario = ScenarioSpec("c", "fake", DemandType.ROUTINE, 300, 1, coordination_enabled=True)
    runner = SimulationRunner(
        RunRequest(RunId(1), scenario, ControlMode.ADAPTIVE),
        corridor(),
        [Path("x.rou.xml")],
        sim,
        ControllerFactory(LIMITS, ScoreWeights()),
        LIMITS,
    )
    runner.execute()
    decisions: tuple[PhaseDecisionLog, ...] = runner.collector.decisions
    assert any("SPILLBACK GUARD" in d.reason for d in decisions if d.tls_id == J1)


def test_phase_command_is_not_mutated_by_annotation() -> None:
    cmd = PhaseCommand("EXTEND", 0, 5, "why")
    assert dataclasses.replace(cmd, reason="why [x]").reason != cmd.reason
