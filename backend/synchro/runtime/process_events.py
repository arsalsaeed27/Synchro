"""The parent's side of the event stream: listeners that follow a run in another process."""

from __future__ import annotations

from synchro.domain.value_objects import RunSummary
from synchro.errors import UnknownMessageError
from synchro.ids import IncidentId
from synchro.runtime.events import RunEventListener, StepSnapshot
from synchro.runtime.messages import (
    DecisionMade,
    Event,
    FrameProduced,
    ImpactsMeasured,
    IncidentChanged,
    IncidentRejected,
    MetricsSampled,
    ModeSwitched,
    RunFailed,
    RunFinished,
    RunNote,
    RunStarted,
    RunStopped,
    StateChanged,
)


class ProcessRunListener(RunEventListener):
    """A RunEventListener that also hears about the worker's life cycle.

    ``on_step`` is not called across processes (a StepSnapshot is not sent); live positions arrive
    as ready-made frames through ``on_frame``.
    """

    def on_step(self, snapshot: StepSnapshot) -> None:
        """Not used on the parent side."""

    def on_run_end(self, summary: RunSummary) -> None:  # noqa: B027 - optional here
        """The run completed with these results."""

    def on_started(self, route_file: str) -> None:  # noqa: B027
        """The simulation is up."""

    def on_frame(self, frame: dict[str, object]) -> None:  # noqa: B027
        """A live snapshot."""

    def on_state(self, paused: bool, speed: str, sim_time_sec: int) -> None:  # noqa: B027
        """Paused, resumed or speed changed."""

    def on_stopped(self, sim_time_sec: int) -> None:  # noqa: B027
        """The run was stopped on request."""

    def on_failed(self, message: str) -> None:  # noqa: B027
        """The run failed."""

    def on_rejected(self, incident_id: IncidentId, reason: str) -> None:  # noqa: B027
        """The worker could not apply an incident (only its id crosses the boundary)."""

    def close(self) -> None:  # noqa: B027
        """No more events will come."""


FINAL_EVENTS = (RunFinished, RunStopped, RunFailed)


def dispatch(event: Event, listener: ProcessRunListener) -> None:
    """Call the hook that matches ``event`` (UnknownMessageError for an unknown type)."""
    # SC: downcasting — the queue hands over the base type Event; a checked isinstance narrows it
    # before a subclass field is read (Java: instanceof then cast). Unknown subclasses raise.
    if isinstance(event, FrameProduced):
        listener.on_frame(event.frame)
    elif isinstance(event, DecisionMade):
        listener.on_decision(event.decision)
    elif isinstance(event, MetricsSampled):
        listener.on_metrics(event.samples)
    elif isinstance(event, IncidentChanged):
        if event.change.state == "applied":
            listener.on_incident_started(event.change)
        else:
            listener.on_incident_ended(event.change)
    elif isinstance(event, IncidentRejected):
        listener.on_rejected(event.incident_id, event.reason)
    elif isinstance(event, ImpactsMeasured):
        listener.on_incident_impacts(event.impacts)
    elif isinstance(event, RunNote):
        listener.on_run_note(event.note)
    elif isinstance(event, ModeSwitched):
        listener.on_mode_switch(event.time_sec, event.mode)
    elif isinstance(event, StateChanged):
        listener.on_state(event.paused, event.speed.value, event.sim_time_sec)
    elif isinstance(event, RunStarted):
        listener.on_started(event.route_file)
    elif isinstance(event, RunFinished):
        listener.on_run_end(event.summary)
    elif isinstance(event, RunStopped):
        listener.on_stopped(event.sim_time_sec)
    elif isinstance(event, RunFailed):
        listener.on_failed(event.message)
    else:
        raise UnknownMessageError(f"Unknown event {type(event).__name__}", run_id=event.run_id)
