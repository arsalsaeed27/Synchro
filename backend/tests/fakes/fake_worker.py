"""Stand-in worker processes for SimulationManager tests (top level, so "spawn" can import them)."""

from __future__ import annotations

import os
import queue
import time
from dataclasses import dataclass
from multiprocessing.queues import Queue

from synchro.domain.value_objects import RunSummary
from synchro.runtime.messages import (
    Command,
    Event,
    FrameProduced,
    RunFinished,
    RunJob,
    RunStopped,
    StopRun,
)

SUMMARY = RunSummary(1.0, 2.0, 3, 4.0, 5, 6, 60)


def finishes(job: RunJob, commands: Queue[Command], events: Queue[Event]) -> None:
    events.put(FrameProduced(job.run_id, {"t": 1.0, "slot": job.worker_index}))
    events.put(RunFinished(job.run_id, SUMMARY))


def waits_for_stop(job: RunJob, commands: Queue[Command], events: Queue[Event]) -> None:
    events.put(FrameProduced(job.run_id, {"t": 1.0}))
    while True:
        try:
            command = commands.get(timeout=30)
        except queue.Empty:
            return
        if isinstance(command, StopRun):
            events.put(RunStopped(job.run_id, 7))
            return
        events.put(FrameProduced(job.run_id, {"t": 2.0, "got": type(command).__name__}))


def ignores_stop(job: RunJob, commands: Queue[Command], events: Queue[Event]) -> None:
    events.put(FrameProduced(job.run_id, {"t": 1.0}))
    time.sleep(60)


def crashes(job: RunJob, commands: Queue[Command], events: Queue[Event]) -> None:
    os._exit(3)  # dies without a word


@dataclass(frozen=True)
class Mystery(Event):
    """An event type the parent does not know."""


def sends_nonsense(job: RunJob, commands: Queue[Command], events: Queue[Event]) -> None:
    events.put(Mystery(job.run_id))
    events.put(RunFinished(job.run_id, SUMMARY))
