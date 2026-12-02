"""Checked downcast from SignalController to AdaptiveController (runtime/debug.py)."""

from __future__ import annotations

import pytest

from synchro.control.controller_factory import ControllerFactory
from synchro.control.signal_controller import SignalController
from synchro.domain.enums import ControlMode
from synchro.domain.value_objects import JunctionState, ScoreWeights, TimingLimits
from synchro.ids import TlsId
from synchro.runtime import debug
from tests.fakes.fake_simulator import make_junction

FACTORY = ControllerFactory(TimingLimits(), ScoreWeights())
JUNCTION = make_junction()


def test_downcast_to_adaptive_succeeds() -> None:
    controller: SignalController = FACTORY.create(ControlMode.ADAPTIVE, JUNCTION)
    controller.decide(JunctionState(TlsId("C"), {"N": 4}, {}, {}, 0, 20.0, 2), 0)
    assert debug.as_adaptive(controller) is controller
    assert debug.last_scores(controller) == {0: 0.0, 1: 4.0}


def test_downcast_of_wrong_type_raises_type_error() -> None:
    """Python's counterpart of Java's ClassCastException."""
    controller: SignalController = FACTORY.create(ControlMode.FIXED_TIMER, JUNCTION)
    with pytest.raises(TypeError, match="FixedTimerController for C is not an AdaptiveController"):
        debug.last_scores(controller)
