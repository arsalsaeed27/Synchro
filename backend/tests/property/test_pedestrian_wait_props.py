"""Property: with the rule on, no pedestrian ever waits longer than 60 s + clearance (65 s).

The real SimulationRunner drives a fake junction. The controller is adversarial: it asks for random
commands (including ones that would starve the crossing) and only SafetyGuard stands in the way.
"""

from __future__ import annotations

from pathlib import Path
from typing import get_args

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from synchro.control.controller_factory import ControllerFactory
from synchro.control.safety_guard import SafetyGuard
from synchro.control.signal_controller import IncidentView, ScoreAdjuster, SignalController
from synchro.domain.enums import ControlMode, DemandType
from synchro.domain.network_spec import JunctionSpec
from synchro.domain.value_objects import (
    JunctionState,
    PhaseAction,
    PhaseCommand,
    ScenarioSpec,
    ScoreWeights,
    TimingLimits,
)
from synchro.ids import RunId, TlsId
from synchro.runtime.simulation_runner import RunRequest, SimulationRunner
from tests.fakes.fake_simulator import FakeSimulator, make_junction, make_network

LIMITS = TimingLimits()
J2 = TlsId("J2")
BOUND = LIMITS.ped_max_wait + LIMITS.clearance
DURATION = 600

Command = tuple[PhaseAction, int, int]


class Adversary(SignalController):
    """Replays arbitrary commands through the guard."""

    mode = ControlMode.ADAPTIVE

    def __init__(self, junction: JunctionSpec, script: list[Command], guard: SafetyGuard) -> None:
        super().__init__(junction)
        self._script = script
        self._guard = guard
        self._i = 0

    def decide(self, state: JunctionState, t: int) -> PhaseCommand:
        action, target, duration = self._script[self._i % len(self._script)]
        self._i += 1
        return self._guard.enforce(PhaseCommand(action, target, duration, "adversary"), state)


class AdversaryFactory(ControllerFactory):
    def __init__(self, script: list[Command]) -> None:
        super().__init__(LIMITS, ScoreWeights())
        self._script = script

    def create(
        self,
        mode: ControlMode,
        junction: JunctionSpec,
        *,
        incidents: IncidentView | None = None,
        coordination: ScoreAdjuster | None = None,
    ) -> SignalController:
        return Adversary(junction, self._script, SafetyGuard(LIMITS))


commands = st.lists(
    st.tuples(
        st.sampled_from(get_args(PhaseAction)),
        st.integers(min_value=0, max_value=1),  # never asks for WALK itself
        st.integers(min_value=0, max_value=120),
    ),
    min_size=1,
    max_size=30,
)
arrivals = st.lists(st.integers(min_value=1, max_value=DURATION - 1), min_size=1, max_size=40)


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(script=commands, peds=arrivals)
def test_no_pedestrian_waits_longer_than_limit_plus_clearance(
    script: list[Command], peds: list[int]
) -> None:
    junction = make_junction(
        "J2", (("E–W", ("E", "W"), 40), ("N–S", ("N", "S"), 40), ("WALK", ("P",), 15))
    )
    sim = FakeSimulator(ped_arrivals={J2: [float(p) for p in peds]})
    runner = SimulationRunner(
        RunRequest(
            RunId(1),
            ScenarioSpec("p", "fake", DemandType.ROUTINE, DURATION, 1),
            ControlMode.ADAPTIVE,
        ),
        make_network(junction),
        [Path("fake.rou.xml")],
        sim,
        AdversaryFactory(script),
        LIMITS,
    )
    runner.execute()
    assert sim.longest_ped_wait() <= BOUND, sim.longest_ped_wait()
