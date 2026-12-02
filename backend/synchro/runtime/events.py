"""Run events and the RunEventListener observer interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass

from synchro.domain.value_objects import (
    CompletedTrip,
    JunctionState,
    PhaseDecisionLog,
    RunSummary,
)
from synchro.ids import TlsId


@dataclass(frozen=True, slots=True)
class StepSnapshot:
    """State after one simulation step, sent to every listener."""

    time_sec: float
    junctions: Mapping[TlsId, JunctionState]
    completed: tuple[CompletedTrip, ...]
    running: int
    departed: int


# SC: abstract functions — Observer interface as an ABC: listeners MUST implement on_step and
# on_run_end; on_decision is an optional hook with a default (Java: interface + default method).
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
