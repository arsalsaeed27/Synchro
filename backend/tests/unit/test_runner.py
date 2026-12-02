"""SimulationRunner against the FakeSimulator: signal stages, timing, listeners, pacing, cleanup."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from synchro.control.controller_factory import ControllerFactory
from synchro.control.signal_controller import SignalController
from synchro.domain.enums import ControlMode, DemandType, RunSpeed
from synchro.domain.value_objects import (
    PhaseDecisionLog,
    RunSummary,
    ScenarioSpec,
    ScoreWeights,
    TimingLimits,
)
from synchro.ids import RunId, TlsId
from synchro.runtime.events import RunEventListener, StepSnapshot
from synchro.runtime.simulation_runner import RunRequest, SimulationRunner
from tests.fakes.fake_simulator import FakeSimulator, make_junction, make_network

C = TlsId("C")
LIMITS = TimingLimits()


class Recorder(RunEventListener):
    def __init__(self) -> None:
        self.steps: list[StepSnapshot] = []
        self.decisions: list[PhaseDecisionLog] = []
        self.summaries: list[RunSummary] = []

    def on_step(self, snapshot: StepSnapshot) -> None:
        self.steps.append(snapshot)

    def on_run_end(self, summary: RunSummary) -> None:
        self.summaries.append(summary)

    def on_decision(self, log: PhaseDecisionLog) -> None:
        self.decisions.append(log)


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def make_runner(
    sim: FakeSimulator,
    mode: ControlMode,
    duration: int = 300,
    listeners: Sequence[RunEventListener] = (),
    speed: RunSpeed = RunSpeed.MAX,
    clock: FakeClock | None = None,
    junction_phases: Sequence[tuple[str, tuple[str, ...], int]] | None = None,
) -> SimulationRunner:
    junction = make_junction() if junction_phases is None else make_junction("C", junction_phases)
    scenario = ScenarioSpec("t", "fake", DemandType.ROUTINE, duration, 1)
    clk = clock or FakeClock()
    return SimulationRunner(
        RunRequest(RunId(7), scenario, mode, speed=speed),
        make_network(junction),
        [Path("fake.rou.xml")],
        sim,
        ControllerFactory(LIMITS, ScoreWeights()),
        LIMITS,
        listeners=listeners,
        clock=clk,
        sleep=clk.sleep,
    )


def test_fixed_timer_runs_a_90_s_cycle() -> None:
    sim = FakeSimulator()
    make_runner(sim, ControlMode.FIXED_TIMER, duration=200).execute()
    calls = [(t, i) for t, tls, i in sim.set_phase_calls]
    # green E–W 0..40, yellow 40..43, all-red 43..45, green N–S 45..85, ..., green E–W again at 90
    assert calls[:7] == [(0, 0), (40, 1), (43, 2), (45, 3), (85, 4), (88, 5), (90, 0)]
    greens = sim.green_intervals(C)
    assert [round(end - start) for _, start, end in greens] == [40, 40, 40, 40]


def test_adaptive_greens_stay_within_10_and_60_s() -> None:
    sim = FakeSimulator(rates={C: {"E": 0.30, "W": 0.25, "N": 0.10, "S": 0.08}})
    make_runner(sim, ControlMode.ADAPTIVE, duration=900).execute()
    greens = sim.green_intervals(C)
    assert len(greens) > 4, "adaptive control never switched"
    assert all(10 <= end - start <= 60 for _, start, end in greens)
    # every switch passes through yellow (3 s) and all-red (2 s)
    indices = [i for _, _, i in sim.set_phase_calls]
    for k, i in enumerate(indices):
        if i % 3 == 1:  # a yellow
            assert indices[k + 1] == i + 1


def test_adaptive_gives_more_green_to_the_busier_road() -> None:
    sim = FakeSimulator(rates={C: {"E": 0.30, "W": 0.30, "N": 0.04, "S": 0.04}})
    make_runner(sim, ControlMode.ADAPTIVE, duration=1800).execute()
    green = {0: 0.0, 1: 0.0}
    for phase, start, end in sim.green_intervals(C):
        green[phase] += end - start
    assert green[0] > 2 * green[1]


def test_adaptive_serves_the_walk_phase_when_pedestrians_wait() -> None:
    phases = (("E–W", ("E", "W"), 40), ("N–S", ("N", "S"), 40), ("WALK", ("P",), 15))
    sim = FakeSimulator(rates={C: {"E": 0.05, "N": 0.05, "P": 0.2}})
    make_runner(sim, ControlMode.ADAPTIVE, duration=600, junction_phases=phases).execute()
    assert any(phase == 2 for phase, _, _ in sim.green_intervals(C))


def test_listeners_are_notified() -> None:
    rec = Recorder()
    sim = FakeSimulator(rates={C: {"E": 0.2, "N": 0.2}})
    runner = make_runner(sim, ControlMode.ADAPTIVE, duration=120, listeners=[rec])
    summary = runner.execute()
    assert len(rec.steps) == 120
    assert rec.summaries == [summary]
    assert rec.decisions and all(d.reason for d in rec.decisions)
    assert runner.collector.decisions == tuple(rec.decisions)
    assert len(runner.collector.snapshots) == 12  # every 10 s
    assert summary.vehicles_completed > 0


def test_decision_log_records_from_and_to_phase() -> None:
    rec = Recorder()
    make_runner(FakeSimulator(), ControlMode.FIXED_TIMER, duration=100, listeners=[rec]).execute()
    switches = [d for d in rec.decisions if d.action == "SWITCH"]
    assert [(d.sim_time_sec, d.from_phase, d.to_phase) for d in switches] == [
        (40, 0, 1),
        (85, 1, 0),
    ]
    assert switches[0].green_sec == 40.0


@pytest.mark.parametrize(("speed", "expected"), [(RunSpeed.X3, 100.0), (RunSpeed.X6, 50.0)])
def test_pacing(speed: RunSpeed, expected: float) -> None:
    clock = FakeClock()
    make_runner(FakeSimulator(), ControlMode.FIXED_TIMER, 300, speed=speed, clock=clock).execute()
    assert sum(clock.slept) == pytest.approx(expected)


def test_max_speed_never_sleeps() -> None:
    clock = FakeClock()
    make_runner(FakeSimulator(), ControlMode.FIXED_TIMER, 300, clock=clock).execute()
    assert clock.slept == []


def test_simulator_is_closed_when_the_run_crashes() -> None:
    sim = FakeSimulator(fail_on_step=10)
    with pytest.raises(RuntimeError, match="simulated crash"):
        make_runner(sim, ControlMode.ADAPTIVE).execute()
    assert sim.started and sim.closed


def test_simulator_is_closed_after_a_normal_run() -> None:
    sim = FakeSimulator()
    make_runner(sim, ControlMode.FIXED_TIMER, duration=30).execute()
    assert sim.closed


def test_controllers_are_held_as_base_type_and_scores_need_adaptive() -> None:
    runner = make_runner(FakeSimulator(rates={C: {"N": 0.2}}), ControlMode.ADAPTIVE, 60)
    runner.execute()
    controllers: list[SignalController] = runner.controllers
    assert len(controllers) == 1
    scores: Mapping[int, float] = runner.scores_of(C)
    assert set(scores) == {0, 1}

    fixed = make_runner(FakeSimulator(), ControlMode.FIXED_TIMER, 30)
    fixed.execute()
    with pytest.raises(TypeError):
        fixed.scores_of(C)
