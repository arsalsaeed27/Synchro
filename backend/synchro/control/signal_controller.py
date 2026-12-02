"""SignalController: the Strategy interface every junction controller implements.

Also defines the two extension points the adaptive controller consults, so that M2 can plug in
incidents/emergency pre-emption (``IncidentView``, implemented by IncidentManager) and coordination
(``ScoreAdjuster``, implemented by CoordinationModule) without changing the controller.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from typing import ClassVar, Protocol

from synchro.domain.enums import ControlMode
from synchro.domain.network_spec import JunctionSpec
from synchro.domain.value_objects import (
    EmergencyAlert,
    JunctionState,
    NetworkState,
    PhaseCommand,
)
from synchro.ids import TlsId


# SC: abstract functions — an ABC with an @abstractmethod cannot be instantiated, and neither can a
# subclass that forgets to implement decide() (both raise TypeError; Java: abstract class).
class SignalController(ABC):
    """Decides, for one junction, whether to extend the current green, hold, or switch."""

    # SC: types of variables — class variable (ClassVar): one value per class, shared by all its
    # instances, like a Java static field. Each concrete controller sets its own mode.
    mode: ClassVar[ControlMode]

    def __init__(self, junction: JunctionSpec) -> None:
        # SC: types of variables — instance variable (each controller has its own junction).
        self.junction = junction

    @abstractmethod
    def decide(self, state: JunctionState, t: int) -> PhaseCommand:
        """Return the next command for this junction at simulation time ``t`` (seconds)."""

    def observe_network(self, net: NetworkState) -> None:  # noqa: B027 - optional hook
        """Receive network-wide measurements before a decision (default: not interested)."""

    def emergency_phase(self, state: JunctionState) -> int | None:
        """The phase an approaching emergency vehicle needs; None if this controller ignores them."""
        del state
        return None

    def redirect_clearance(self, state: JunctionState) -> PhaseCommand | None:
        """During yellow/all-red: the emergency green to go to afterwards, with its clearance."""
        del state
        return None

    def phase_name(self, index: int) -> str:
        """Human-readable name of a logical phase (used in decision reasons)."""
        return self.junction.phases[index].name


class IncidentView(Protocol):
    """What the adaptive controller asks about incidents (implemented by IncidentManager, M2)."""

    def get_capacity_factors(self, tls_id: TlsId) -> Mapping[str, float]:
        """Capacity factor per approach (1.0 = normal; missing approaches count as 1.0)."""
        ...

    def emergency_approach(self, tls_id: TlsId) -> str | None:
        """Approach an emergency vehicle is about to use, or None."""
        ...

    def emergency_alert(self, tls_id: TlsId) -> EmergencyAlert | None:
        """The approaching emergency vehicle: which arm and how far."""
        ...

    def notes(self, tls_id: TlsId) -> tuple[str, ...]:
        """Human-readable notes on incidents affecting this junction (for decision reasons)."""
        ...


class ScoreAdjuster(Protocol):
    """Coordination hook (implemented by ``JunctionCoordination``)."""

    def approach_factors(self, net: NetworkState) -> Mapping[str, float]:
        """Spillback factor per approach; approaches not listed are 1.0."""
        ...

    def adjust_scores(self, scores: Mapping[int, float], net: NetworkState) -> Mapping[int, float]:
        """Return phase scores adjusted for the green wave."""
        ...

    def spill_note(self, approach_id: str, net: NetworkState) -> str:
        """Explanation of an approach's spillback factor."""
        ...

    def wave_note(self, phase: int, net: NetworkState) -> str | None:
        """Explanation of a green-wave boost on a phase, if any."""
        ...


class NoIncidents:
    """IncidentView used until M2: no incidents, every approach at full capacity."""

    def get_capacity_factors(self, tls_id: TlsId) -> Mapping[str, float]:
        """No reductions."""
        del tls_id
        return {}

    def emergency_approach(self, tls_id: TlsId) -> str | None:
        """Never an emergency."""
        del tls_id
        return None

    def emergency_alert(self, tls_id: TlsId) -> EmergencyAlert | None:
        """Never an emergency."""
        del tls_id
        return None

    def notes(self, tls_id: TlsId) -> tuple[str, ...]:
        """Nothing to report."""
        del tls_id
        return ()
