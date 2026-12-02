"""An in-memory RunLauncher for API tests: records jobs and commands, starts no process."""

from __future__ import annotations

from synchro.errors import CapacityExceededError, RunNotActiveError
from synchro.ids import RunId
from synchro.runtime.messages import Command, RunJob, StopRun


class FakeLauncher:
    def __init__(self, capacity: int = 4) -> None:
        self.capacity = capacity
        self.reserved: set[int] = set()
        self.jobs: dict[RunId, RunJob] = {}
        self.slots: dict[RunId, int] = {}
        self.commands: list[tuple[RunId, Command]] = []
        self.fail_launch = False

    def reserve(self) -> int:
        free = [s for s in range(self.capacity) if s not in self.reserved]
        if not free:
            raise CapacityExceededError(f"{self.capacity} simulations are already running")
        self.reserved.add(free[0])
        return free[0]

    def release(self, slot: int) -> None:
        self.reserved.discard(slot)

    def launch(self, job: RunJob, slot: int) -> None:
        if self.fail_launch:
            raise OSError("no process for you")
        self.jobs[job.run_id] = job
        self.slots[job.run_id] = slot

    def stop(self, run_id: RunId) -> None:
        self.send(run_id, StopRun())

    def send(self, run_id: RunId, command: Command) -> None:
        if not self.is_active(run_id):
            raise RunNotActiveError(f"Run {run_id} is not running", run_id=run_id)
        self.commands.append((run_id, command))

    def is_active(self, run_id: RunId) -> bool:
        return run_id in self.jobs

    def finish(self, run_id: RunId) -> None:
        self.jobs.pop(run_id)
        self.release(self.slots.pop(run_id))
