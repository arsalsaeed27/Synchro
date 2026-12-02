"""Abstract classes refuse instantiation; the Protocol is satisfied structurally."""

from __future__ import annotations

import pytest

from synchro.control.signal_controller import SignalController
from synchro.domain.value_objects import JunctionState, PhaseCommand, RunSummary
from synchro.runtime.events import RunEventListener, StepSnapshot
from synchro.sim.traffic_simulator import TrafficSimulator
from tests.fakes.fake_simulator import FakeSimulator, make_junction


def test_signal_controller_abc_cannot_be_instantiated() -> None:
    with pytest.raises(TypeError, match="abstract"):
        SignalController(make_junction())  # type: ignore[abstract]


def test_incomplete_controller_subclass_cannot_be_instantiated() -> None:
    class Forgetful(SignalController):
        pass  # no decide()

    with pytest.raises(TypeError, match="decide"):
        Forgetful(make_junction())  # type: ignore[abstract]


def test_complete_controller_subclass_works() -> None:
    class AlwaysHold(SignalController):
        def decide(self, state: JunctionState, t: int) -> PhaseCommand:
            return PhaseCommand("HOLD", state.current_phase, 5, "always hold")

    assert AlwaysHold(make_junction()).phase_name(1) == "N–S"


def test_run_event_listener_abc() -> None:
    with pytest.raises(TypeError):
        RunEventListener()  # type: ignore[abstract]

    class OnlySteps(RunEventListener):
        def on_step(self, snapshot: StepSnapshot) -> None:
            pass

    with pytest.raises(TypeError, match="on_run_end"):
        OnlySteps()  # type: ignore[abstract]

    class Complete(OnlySteps):
        def on_run_end(self, summary: RunSummary) -> None:
            pass

    Complete().on_decision  # optional hook has a default  # noqa: B018


def test_fake_simulator_satisfies_protocol_without_inheriting() -> None:
    fake = FakeSimulator()
    # SC: type compatibility — structural: mypy accepts this assignment because the methods match,
    # and runtime_checkable lets isinstance() check the method names too.
    sim: TrafficSimulator = fake
    assert isinstance(sim, TrafficSimulator)
    assert TrafficSimulator not in type(fake).__mro__


def test_unrelated_object_is_not_a_simulator() -> None:
    assert not isinstance(object(), TrafficSimulator)
