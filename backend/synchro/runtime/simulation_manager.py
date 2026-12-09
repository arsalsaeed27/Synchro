"""SimulationManager: owns the worker processes and their queues (ARCHITECTURE.md §3).

One instance per API process (singleton). It starts each run in its own OS process with the "spawn"
start method, forwards commands, and has one thread per run that hands the worker's events to the
run's listeners. This process never imports traci.

LIMITATION: the singleton is per API process; run only one uvicorn worker.
"""

from __future__ import annotations

import dataclasses
import logging
import multiprocessing
import queue
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from multiprocessing.context import SpawnContext
from multiprocessing.process import BaseProcess
from multiprocessing.queues import Queue
from typing import ClassVar, Final

from synchro.errors import CapacityExceededError, RunNotActiveError
from synchro.ids import RunId
from synchro.runtime.messages import Command, Event, RunJob, StopRun
from synchro.runtime.process_events import FINAL_EVENTS, ProcessRunListener, dispatch
from synchro.runtime.worker import run_worker

log = logging.getLogger(__name__)

# SC: types of variables — module constants (Final).
MAX_CONCURRENT_RUNS: Final = 4
STOP_GRACE_SEC: Final = 30.0
EVENT_POLL_SEC: Final = 0.2

ListenerFactory = Callable[[RunJob], Sequence[ProcessRunListener]]
WorkerTarget = Callable[[RunJob, "Queue[Command]", "Queue[Event]"], None]


@dataclass
class _Handle:
    """One running worker (mutable bookkeeping, guarded by the manager's lock)."""

    job: RunJob
    slot: int
    process: BaseProcess
    commands: Queue[Command]
    events: Queue[Event]
    thread: threading.Thread | None = None
    stop_deadline: float | None = None


# SC: Singleton — one registry of running simulations per process, reached with get_instance().
# The lock makes creation and every change thread-safe: API handlers run on a thread pool.
# (Java: a private constructor with a static synchronized getInstance().)
class SimulationManager:
    """Starts, controls and cleans up simulation worker processes."""

    # SC: types of variables — class variables shared by all instances (Java: static fields).
    _instance: ClassVar[SimulationManager | None] = None
    _instance_lock: ClassVar[threading.Lock] = threading.Lock()

    def __init__(
        self,
        max_concurrent: int = MAX_CONCURRENT_RUNS,
        *,
        worker: WorkerTarget = run_worker,
        stop_grace_sec: float = STOP_GRACE_SEC,
    ) -> None:
        # SC: types of variables — instance variables.
        self.max_concurrent = max_concurrent
        self._worker = worker
        self._stop_grace = stop_grace_sec
        self._context: SpawnContext = multiprocessing.get_context("spawn")
        self._listeners: ListenerFactory = lambda job: ()
        self._lock = threading.RLock()
        self._reserved: set[int] = set()
        self._runs: dict[RunId, _Handle] = {}

    @classmethod
    def get_instance(cls) -> SimulationManager:
        """The process-wide manager, created on first use."""
        with cls._instance_lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    @classmethod
    def reset_instance(cls) -> None:
        """For tests only: stop every run and forget the singleton."""
        with cls._instance_lock:
            instance, cls._instance = cls._instance, None
        if instance is not None:
            instance.shutdown()

    def configure(self, max_concurrent: int, listeners: ListenerFactory) -> None:
        """Set the limit and the observers of future runs."""
        with self._lock:
            self.max_concurrent = max_concurrent
            self._listeners = listeners

    # -------------------------------------------------------------------------------- launcher
    def reserve(self) -> int:
        """Claim a worker slot (also its TraCI port); CapacityExceededError when all are busy."""
        with self._lock:
            for slot in range(self.max_concurrent):
                if slot not in self._reserved:
                    self._reserved.add(slot)
                    return slot
        raise CapacityExceededError(
            f"{self.max_concurrent} simulations are already running; stop one or wait"
        )

    def release(self, slot: int) -> None:
        """Give back a slot that was never used."""
        with self._lock:
            if all(h.slot != slot for h in self._runs.values()):
                self._reserved.discard(slot)

    def launch(self, job: RunJob, slot: int) -> None:
        """Start the worker process and the thread that follows it."""
        listeners = list(self._listeners(job))
        commands: Queue[Command] = self._context.Queue()
        events: Queue[Event] = self._context.Queue()
        process = self._context.Process(
            target=self._worker,
            args=(dataclasses.replace(job, worker_index=slot), commands, events),
            name=f"synchro-run-{job.run_id}",
            daemon=True,
        )
        try:
            process.start()
        except BaseException:
            for listener in listeners:
                listener.close()
            raise
        handle = _Handle(job, slot, process, commands, events)
        handle.thread = threading.Thread(
            target=self._follow,
            args=(handle, listeners),
            name=f"follow-run-{job.run_id}",
            daemon=True,
        )
        with self._lock:
            self._runs[job.run_id] = handle
        handle.thread.start()
        log.info("run %s started in process %s (slot %s)", job.run_id, process.pid, slot)

    def is_active(self, run_id: RunId) -> bool:
        """Whether the run still has a worker."""
        with self._lock:
            return run_id in self._runs

    def active_runs(self) -> tuple[RunId, ...]:
        """Ids of the runs with a worker."""
        with self._lock:
            return tuple(self._runs)

    def process_id(self, run_id: RunId) -> int | None:
        """OS process id of a run's worker (diagnostics and tests)."""
        with self._lock:
            handle = self._runs.get(run_id)
            return handle.process.pid if handle else None

    def send(self, run_id: RunId, command: Command) -> None:
        """Deliver a command to a run."""
        with self._lock:
            handle = self._runs.get(run_id)
            if handle is None:
                raise RunNotActiveError(f"Run {run_id} is not running", run_id=run_id)
            if isinstance(command, StopRun) and handle.stop_deadline is None:
                handle.stop_deadline = time.monotonic() + self._stop_grace
            handle.commands.put(command)

    def stop(self, run_id: RunId) -> None:
        """Ask a run to stop; it is killed if it has not obeyed within the grace period."""
        self.send(run_id, StopRun())

    def wait(self, run_id: RunId, timeout: float) -> bool:
        """Block until the run is over and recorded; False if it is still going."""
        with self._lock:
            handle = self._runs.get(run_id)
        if handle is None or handle.thread is None:
            return True
        handle.thread.join(timeout)
        return not handle.thread.is_alive()

    def shutdown(self, timeout: float = STOP_GRACE_SEC) -> None:
        """Stop every run and wait; kill what does not stop (called when the API shuts down)."""
        with self._lock:
            handles = list(self._runs.values())
        for handle in handles:
            handle.commands.put(StopRun())
        deadline = time.monotonic() + timeout
        for handle in handles:
            if handle.thread is not None:
                handle.thread.join(max(0.0, deadline - time.monotonic()))
            if handle.process.is_alive():
                log.warning("run %s did not stop; killing its process", handle.job.run_id)
                handle.process.kill()
                if handle.thread is not None:
                    handle.thread.join(5)

    # ------------------------------------------------------------------------ follower thread
    def _follow(self, handle: _Handle, listeners: list[ProcessRunListener]) -> None:
        finished = False
        last: Event | None = None
        try:
            while not finished:
                event = self._next_event(handle)
                if event is None:
                    break
                last = event
                for listener in listeners:
                    try:
                        dispatch(event, listener)
                    except Exception:  # one broken observer must not silence the others
                        log.exception("run %s: a listener failed", handle.job.run_id)
                finished = isinstance(event, FINAL_EVENTS)
            if not finished:
                handle.process.join(timeout=2)  # so that its exit code is known
                reason = self.describe_early_end(handle.process.exitcode, last)
                log.error("run %s: %s", handle.job.run_id, reason)
                for listener in listeners:
                    listener.on_failed(reason)
        finally:
            handle.process.join(timeout=10)
            if handle.process.is_alive():
                handle.process.kill()
            for listener in listeners:
                listener.close()  # returns when the listener has written everything
            with self._lock:
                self._runs.pop(handle.job.run_id, None)
                self._reserved.discard(handle.slot)
            log.info("run %s is over", handle.job.run_id)

    @staticmethod
    def describe_early_end(exit_code: int | None, last: Event | None) -> str:
        """Why a worker's story stopped without a final event, with the context to trace it.

        A worker that is killed from outside (a server reload, Ctrl+C, the task manager) leaves
        no traceback: SUMO only logs "TraCI requested termination". The exit code and the last
        thing the worker said are all there is, so they go into the failure message.

        Args:
            exit_code: The worker process's exit code (negative: killed by a signal), if known.
            last: The last event the worker sent, if any.

        Returns:
            One sentence for the run's error message and the log.
        """
        code = "still running" if exit_code is None else f"exit code {exit_code}"
        if last is None:
            said = "it sent no event"
        else:
            at = getattr(last, "time_sec", getattr(last, "sim_time_sec", None))
            said = f"last event {type(last).__name__}" + (f" at {at} s" if at is not None else "")
        return f"The simulation process ended unexpectedly ({code}; {said})"

    def _next_event(self, handle: _Handle) -> Event | None:
        """The next event, or None when the worker is gone and its queue is empty."""
        while True:
            try:
                return handle.events.get(timeout=EVENT_POLL_SEC)
            except queue.Empty:
                pass
            except (EOFError, OSError):
                return None
            if not handle.process.is_alive():
                try:  # its last words may still be in the pipe
                    return handle.events.get(timeout=1.0)
                except (queue.Empty, EOFError, OSError):
                    return None
            if handle.stop_deadline is not None and time.monotonic() > handle.stop_deadline:
                log.warning("run %s ignored stop; killing its process", handle.job.run_id)
                handle.process.kill()
