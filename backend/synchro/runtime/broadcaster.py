"""Live streaming: from the follower thread of a run to every WebSocket viewer (FRONTEND.md).

The publisher never blocks. Each viewer has its own bounded buffer; when a slow viewer fills it,
the oldest message of the least important kind is dropped:

1. ``snapshot`` and ``metrics`` (a newer one supersedes them),
2. then ``decision``,
3. ``incident``, ``status`` and ``run_end`` are never dropped.
"""

from __future__ import annotations

import dataclasses
import threading
from collections import deque
from collections.abc import Callable, Sequence
from typing import Any, Final

from synchro.domain.incidents import IncidentEvent, IncidentSpec
from synchro.domain.network_spec import NetworkSpec
from synchro.domain.value_objects import MetricSnapshot, PhaseDecisionLog, RunSummary
from synchro.ids import IncidentId, RunId
from synchro.runtime.process_events import ProcessRunListener

Message = dict[str, Any]
Wake = Callable[[], None]

DEFAULT_QUEUE_SIZE: Final = 100
STOPPED_ERROR: Final = "Stopped by user"
_DROP_ORDER: Final = (frozenset({"snapshot", "metrics"}), frozenset({"decision"}))


class Subscription:
    """One viewer: a bounded, thread-safe buffer and a way to wake its reader."""

    def __init__(self, run_id: RunId, maxsize: int, wake: Wake) -> None:
        self.run_id = run_id
        self.dropped = 0
        self._maxsize = maxsize
        self._wake = wake
        self._buffer: deque[Message] = deque()
        self._lock = threading.Lock()

    def push(self, message: Message) -> None:
        """Add a message without ever blocking the caller."""
        with self._lock:
            if len(self._buffer) >= self._maxsize and not self._make_room(message["type"]):
                self.dropped += 1
                return
            self._buffer.append(message)
        self._wake()

    def _make_room(self, incoming: str) -> bool:
        """Drop something older; False if the incoming message should be dropped instead."""
        for kinds in _DROP_ORDER:
            for index, old in enumerate(self._buffer):
                if old["type"] in kinds:
                    del self._buffer[index]
                    self.dropped += 1
                    return True
        # only messages that must arrive are buffered: keep them all, refuse anything droppable
        return not any(incoming in kinds for kinds in _DROP_ORDER)

    def pop(self) -> Message | None:
        """The oldest waiting message, or None."""
        with self._lock:
            return self._buffer.popleft() if self._buffer else None


# SC: Observer — viewers subscribe to a run and are told of each message; the run knows nothing
# about them, and a slow one only fills its own buffer (Java: listeners + BlockingQueue).
class LiveStreamBroadcaster:
    """Fans the messages of each run out to its viewers (Observer, many viewers per run)."""

    def __init__(self, queue_size: int = DEFAULT_QUEUE_SIZE) -> None:
        self._queue_size = queue_size
        self._lock = threading.Lock()
        self._viewers: dict[RunId, set[Subscription]] = {}
        self._last: dict[RunId, dict[str, Message]] = {}  # latest status and snapshot

    def subscribe(self, run_id: RunId, wake: Wake) -> Subscription:
        """A new viewer; it starts with the latest snapshot, if there is one."""
        subscription = Subscription(run_id, self._queue_size, wake)
        with self._lock:
            self._viewers.setdefault(run_id, set()).add(subscription)
            snapshot = self._last.get(run_id, {}).get("snapshot")
            if snapshot is not None:
                subscription.push(snapshot)
        return subscription

    def unsubscribe(self, subscription: Subscription) -> None:
        """Forget a viewer (safe to call twice)."""
        with self._lock:
            viewers = self._viewers.get(subscription.run_id)
            if viewers is None:
                return
            viewers.discard(subscription)
            if not viewers:
                del self._viewers[subscription.run_id]

    def viewer_count(self, run_id: RunId) -> int:
        """Number of connected viewers of a run."""
        with self._lock:
            return len(self._viewers.get(run_id, ()))

    def last_status(self, run_id: RunId) -> Message | None:
        """The latest ``status`` message of a live run."""
        with self._lock:
            return self._last.get(run_id, {}).get("status")

    def publish(self, run_id: RunId, message: Message) -> None:
        """Give a message to every viewer of the run."""
        with self._lock:
            if message["type"] in ("status", "snapshot"):
                self._last.setdefault(run_id, {})[message["type"]] = message
            for subscription in self._viewers.get(run_id, ()):
                subscription.push(message)

    def forget(self, run_id: RunId) -> None:
        """Drop the cached messages of a run that is over."""
        with self._lock:
            self._last.pop(run_id, None)


def status_message(run_id: RunId, status: str, speed: str, paused: bool, t: float) -> Message:
    """The ``status`` message: sent on connect and on every pause, resume or speed change."""
    return {
        "type": "status",
        "run_id": run_id,
        "status": status,
        "speed": speed,
        "paused": paused,
        "t": t,
    }


def run_end_message(status: str, summary: RunSummary | None, error: str | None = None) -> Message:
    """The ``run_end`` message, the last one of a stream."""
    message: Message = {
        "type": "run_end",
        "status": status,
        "summary": dataclasses.asdict(summary) if summary else None,
    }
    if error is not None:
        message["error"] = error
    return message


class BroadcastFeed(ProcessRunListener):
    """Turns the events of one run into stream messages.

    Register it AFTER the RunPersister: listeners are closed in order, so when ``close`` publishes
    ``run_end`` the results are already in the database and a client may fetch them at once.
    """

    def __init__(
        self,
        broadcaster: LiveStreamBroadcaster,
        run_id: RunId,
        network: NetworkSpec,
        speed: str,
        incidents: Sequence[IncidentSpec] = (),
    ) -> None:
        self._broadcaster = broadcaster
        self._run_id = run_id
        self._network = network
        self._speed = speed
        self._paused = False
        self._time = 0.0
        self._incidents = {i.incident_id: i for i in incidents}
        self._end: Message | None = None

    def _publish(self, message: Message) -> None:
        self._broadcaster.publish(self._run_id, message)

    def _status(self) -> None:
        self._publish(
            status_message(self._run_id, "RUNNING", self._speed, self._paused, self._time)
        )

    def on_started(self, route_file: str) -> None:
        """The run is now RUNNING."""
        self._status()

    def on_state(self, paused: bool, speed: str, sim_time_sec: int) -> None:
        """Paused, resumed or speed changed."""
        self._paused, self._speed, self._time = paused, speed, float(sim_time_sec)
        self._status()

    def on_frame(self, frame: dict[str, object]) -> None:
        """Pass the snapshot on as it is."""
        self._time = float(str(frame["t"]))
        self._publish(frame)

    def on_decision(self, log: PhaseDecisionLog) -> None:
        """Name the junction and the phase."""
        junction = self._network.junction(log.tls_id)
        self._publish(
            {
                "type": "decision",
                "t": log.sim_time_sec,
                "junction": junction.name,
                "tls_id": log.tls_id,
                "action": log.action,
                "to": junction.phases[log.to_phase].name,
                "reason": log.reason,
            }
        )

    def on_metrics(self, samples: Sequence[MetricSnapshot]) -> None:
        """The 10-second per-junction samples."""
        if samples:
            self._publish(
                {
                    "type": "metrics",
                    "t": samples[-1].sim_time_sec,
                    "samples": [dataclasses.asdict(s) for s in samples],
                }
            )

    def _incident(self, event: IncidentEvent) -> None:
        incident = event.incident
        self._incidents[incident.incident_id] = incident
        self._publish(
            {
                "type": "incident",
                "t": event.time_sec,
                "id": incident.incident_id,
                "incident_type": incident.kind.value,
                "state": event.state,
                "edge": incident.target_edge_id,
            }
        )

    def on_incident_started(self, event: IncidentEvent) -> None:
        """An incident took effect."""
        self._incident(event)

    def on_incident_ended(self, event: IncidentEvent) -> None:
        """An incident was cleared."""
        self._incident(event)

    def on_rejected(self, incident_id: IncidentId, reason: str) -> None:
        """An incident could not be applied."""
        message: Message = {
            "type": "incident",
            "t": self._time,
            "id": incident_id,
            "state": "rejected",
            "reason": reason,
        }
        known = self._incidents.get(incident_id)
        if known is not None:
            message["incident_type"] = known.kind.value
            message["edge"] = known.target_edge_id
        self._publish(message)

    def on_run_end(self, summary: RunSummary) -> None:
        """Completed: announced by ``close``."""
        self._end = run_end_message("COMPLETED", summary)

    def on_stopped(self, sim_time_sec: int) -> None:
        """Stopped: announced by ``close``."""
        self._end = run_end_message("FAILED", None, STOPPED_ERROR)

    def on_failed(self, message: str) -> None:
        """Failed: announced by ``close``."""
        self._end = run_end_message("FAILED", None, message)

    def close(self) -> None:
        """Announce the end (if the run reached one) and free the cache."""
        if self._end is not None:
            self._publish(self._end)
        self._broadcaster.forget(self._run_id)
