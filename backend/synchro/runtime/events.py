"""Run events and the RunEventListener observer interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from synchro.domain.enums import ControlMode
from synchro.domain.incidents import IncidentEvent, IncidentSpec
from synchro.domain.value_objects import (
    CompletedTrip,
    JunctionState,
    MetricSnapshot,
    PhaseDecisionLog,
    RunSummary,
)
from synchro.ids import TlsId
from synchro.runtime.incident_impact import IncidentImpact


@dataclass(frozen=True, slots=True)
class StepSnapshot:
    """State after one simulation step, sent to every listener."""

    time_sec: float
    junctions: Mapping[TlsId, JunctionState]
    completed: tuple[CompletedTrip, ...]
    running: int
    departed: int
    towed: int = 0


# SC: abstract functions — Observer interface as an ABC: listeners MUST implement on_step and
# on_run_end; on_decision and the incident hooks are optional, with defaults
# (Java: interface with default methods).
class RunEventListener(ABC):
    """Receives events from a SimulationRunner (MetricsCollector now, LiveStreamBroadcaster in M3)."""

    @abstractmethod
    def on_step(self, snapshot: StepSnapshot) -> None:
        """Called after every simulation step."""

    @abstractmethod
    def on_run_end(self, summary: RunSummary) -> None:
        """Called once when the run has finished."""

    def on_decision(self, log: PhaseDecisionLog) -> None:  # noqa: B027 - optional hook
        """Called for every controller decision (default: ignore)."""

    def on_incident_started(self, event: IncidentEvent) -> None:  # noqa: B027 - optional hook
        """Called when an incident takes effect (default: ignore)."""

    def on_incident_ended(self, event: IncidentEvent) -> None:  # noqa: B027 - optional hook
        """Called when an incident is cleared and the network restored (default: ignore)."""

    def on_incident_rejected(self, incident: IncidentSpec, reason: str) -> None:  # noqa: B027
        """Called when an incident could not be applied (default: ignore)."""

    def on_run_note(self, note: dict[str, object]) -> None:  # noqa: B027
        """Called for something worth keeping in the run's events (an ambulance dispatch, ...)."""

    def on_mode_switch(self, time_sec: int, mode: ControlMode) -> None:  # noqa: B027
        """Called when an adaptive run changes between adaptive and fixed-timer control."""

    def on_incident_impacts(self, impacts: Sequence[IncidentImpact]) -> None:  # noqa: B027
        """Called once, just before the run ends (default: ignore)."""

    def on_metrics(self, samples: Sequence[MetricSnapshot]) -> None:  # noqa: B027
        """Called with new metric samples (used across the process boundary; default: ignore)."""
