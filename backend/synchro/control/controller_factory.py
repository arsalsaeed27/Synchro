"""ControllerFactory: builds the right SignalController for a control mode (Factory pattern)."""

from __future__ import annotations

from typing import assert_never

from synchro.config import Settings
from synchro.control.adaptive_controller import AdaptiveController
from synchro.control.coordinated_controller import CoordinatedController
from synchro.control.fixed_timer_controller import FixedTimerController
from synchro.control.safety_guard import SafetyGuard
from synchro.control.signal_controller import (
    IncidentView,
    ScoreAdjuster,
    SignalController,
)
from synchro.domain.enums import ControlMode
from synchro.domain.network_spec import JunctionSpec
from synchro.domain.value_objects import ScoreWeights, TimingLimits


class ControllerFactory:
    """Creates one controller per junction; both modes share one SafetyGuard configuration."""

    def __init__(self, limits: TimingLimits, weights: ScoreWeights) -> None:
        self._limits = limits
        self.weights = weights
        self._guard = SafetyGuard(limits)
        # The fixed-timer baseline is a pre-timed plan: it serves WALK once per cycle and must not
        # be re-timed by the pedestrian rule, or the comparison would no longer be with "today".
        self._fixed_guard = SafetyGuard(limits, pedestrian_priority=False)

    @classmethod
    def from_settings(cls, settings: Settings) -> ControllerFactory:
        """Factory configured from Settings (timing limits + score weights).

        SC: static binding — classmethod helper, resolved on the class (Java: static method).
        """
        return cls(settings.timing, settings.weights)

    def create(
        self,
        mode: ControlMode,
        junction: JunctionSpec,
        *,
        incidents: IncidentView | None = None,
        coordination: ScoreAdjuster | None = None,
    ) -> SignalController:
        """Return a controller for ``junction``.

        SC: type casting returns — the declared return type is the base class SignalController;
        callers program against it and never need a cast (Java: return type of an interface).
        """
        if mode is ControlMode.ADAPTIVE:
            if coordination is not None:
                return CoordinatedController(
                    junction,
                    self._guard,
                    self._limits,
                    self.weights,
                    coordination,
                    incidents=incidents,
                )
            return AdaptiveController(
                junction, self._guard, self._limits, self.weights, incidents=incidents
            )
        if mode is ControlMode.FIXED_TIMER:
            return FixedTimerController(junction, self._fixed_guard, self._limits)
        assert_never(mode)
