"""Typed messages between the API process and the simulation worker processes.

Commands go parent → child, events child → parent, each over a ``multiprocessing`` queue. Every
message is a frozen dataclass: it is pickled to cross the process boundary, and neither side can
change what the other sent.

SC: immutability — frozen dataclasses as inter-process messages (Java: serialisable records).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from synchro.domain.enums import ControlMode, RunSpeed
from synchro.domain.incidents import IncidentEvent, IncidentSpec
from synchro.domain.value_objects import (
    MetricSnapshot,
    PhaseDecisionLog,
    RunSummary,
    ScenarioSpec,
    ScoreWeights,
    TimingLimits,
)
from synchro.domain.weather import WeatherPeriod
from synchro.ids import IncidentId, RunId
from synchro.runtime.incident_impact import IncidentImpact


@dataclass(frozen=True, slots=True)
class RunJob:
    """Everything a worker needs; no database access and no secrets cross the boundary."""

    run_id: RunId
    scenario: ScenarioSpec
    mode: ControlMode
    speed: RunSpeed
    incidents: tuple[IncidentSpec, ...]
    sumo_home: Path
    networks_dir: Path
    runs_dir: Path
    traci_base_port: int
    timing: TimingLimits
    weights: ScoreWeights
    preempt_distance_m: float
    worker_index: int = 0
    weather: tuple[WeatherPeriod, ...] = ()
    live_accidents: bool = False


# ------------------------------------------------------------------------ commands (parent→child)
@dataclass(frozen=True, slots=True)
class Command:
    """Base class of every command."""


@dataclass(frozen=True, slots=True)
class PauseRun(Command):
    """Freeze simulation time."""


@dataclass(frozen=True, slots=True)
class ResumeRun(Command):
    """Continue after a pause."""


@dataclass(frozen=True, slots=True)
class StopRun(Command):
    """End the run now; no summary is produced."""


@dataclass(frozen=True, slots=True)
class ChangeSpeed(Command):
    """Change the pacing."""

    speed: RunSpeed


@dataclass(frozen=True, slots=True)
class InjectIncident(Command):
    """Add an incident to the running simulation."""

    incident: IncidentSpec


@dataclass(frozen=True, slots=True)
class EndIncident(Command):
    """Clear an incident early."""

    incident_id: IncidentId


# -------------------------------------------------------------------------- events (child→parent)
@dataclass(frozen=True, slots=True)
class LookAt(Command):
    """Where a viewer's camera is pointed."""

    x: float
    y: float
    radius: float


@dataclass(frozen=True, slots=True)
class Event:
    """Base class of every event."""

    run_id: RunId


@dataclass(frozen=True, slots=True)
class RunStarted(Event):
    """SUMO is up and the first step is about to run."""

    route_file: str


@dataclass(frozen=True, slots=True)
class FrameProduced(Event):
    """A live ``snapshot`` message (FRONTEND.md protocol), ready to forward."""

    frame: dict[str, Any]


@dataclass(frozen=True, slots=True)
class DecisionMade(Event):
    """A controller decision."""

    decision: PhaseDecisionLog


@dataclass(frozen=True, slots=True)
class IncidentChanged(Event):
    """An incident took effect or was cleared."""

    change: IncidentEvent


@dataclass(frozen=True, slots=True)
class IncidentRejected(Event):
    """An incident could not be applied."""

    incident_id: IncidentId
    reason: str


@dataclass(frozen=True, slots=True)
class MetricsSampled(Event):
    """Per-junction metric samples taken since the previous message."""

    samples: tuple[MetricSnapshot, ...]


@dataclass(frozen=True, slots=True)
class ImpactsMeasured(Event):
    """Before / during / after figures of the run's incidents."""

    impacts: tuple[IncidentImpact, ...]


@dataclass(frozen=True, slots=True)
class ModeSwitched(Event):
    """An adaptive run changed its control mode for the time of day."""

    time_sec: int
    mode: ControlMode


@dataclass(frozen=True, slots=True)
class RunNote(Event):
    """Something to keep in the run's events."""

    note: dict[str, object]


@dataclass(frozen=True, slots=True)
class StateChanged(Event):
    """The worker paused, resumed or changed speed."""

    paused: bool
    speed: RunSpeed
    sim_time_sec: int


@dataclass(frozen=True, slots=True)
class RunFinished(Event):
    """The run reached its end."""

    summary: RunSummary


@dataclass(frozen=True, slots=True)
class RunStopped(Event):
    """The run ended because it was told to."""

    sim_time_sec: int


@dataclass(frozen=True, slots=True)
class RunFailed(Event):
    """The run ended with an error."""

    message: str


class RunLauncher(Protocol):
    """What the services need from the SimulationManager."""

    def reserve(self) -> int:
        """Claim a worker slot; CapacityExceededError when all are busy."""
        ...

    def release(self, slot: int) -> None:
        """Give back a slot that was never used."""
        ...

    def launch(self, job: RunJob, slot: int) -> None:
        """Start the worker process for ``job`` in a reserved slot."""
        ...

    def stop(self, run_id: RunId) -> None:
        """Ask a run to stop; RunNotActiveError if it is not active."""
        ...

    def send(self, run_id: RunId, command: Command) -> None:
        """Deliver a command; RunNotActiveError if the run is not active."""
        ...

    def is_active(self, run_id: RunId) -> bool:
        """Whether a worker is still handling this run."""
        ...
