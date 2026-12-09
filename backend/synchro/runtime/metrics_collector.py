"""MetricsCollector: turns run events into MetricSnapshots, a decision log and a RunSummary (§8).

It only aggregates in memory; the API stores the samples through RunPersister.
"""

from __future__ import annotations

from collections.abc import Collection

from synchro.domain.incidents import IncidentEvent
from synchro.domain.network_spec import PEDESTRIAN_APPROACH
from synchro.domain.value_objects import MetricSnapshot, PhaseDecisionLog, RunSummary
from synchro.ids import IncidentId, TlsId
from synchro.runtime.events import RunEventListener, StepSnapshot
from synchro.runtime.incident_impact import IncidentImpact, TripSample, impact_of

SECONDS_PER_HOUR = 3600


class MetricsCollector(RunEventListener):
    """Aggregates trips and samples junction queues every ``snapshot_interval_sec``."""

    def __init__(
        self,
        snapshot_interval_sec: int = 10,
        excluded_approaches: Collection[str] = (PEDESTRIAN_APPROACH,),
    ) -> None:
        self.snapshot_interval_sec = snapshot_interval_sec
        self._excluded = frozenset(excluded_approaches)
        self._next_sample = snapshot_interval_sec
        self._trips = 0
        self._wait_sum = 0.0
        self._travel_sum = 0.0
        self._throughput: dict[TlsId, int] = {}
        self._snapshots: list[MetricSnapshot] = []
        self._decisions: list[PhaseDecisionLog] = []
        self._incidents: list[IncidentEvent] = []
        self._trip_log: list[TripSample] = []
        self._entered = 0
        self._on_map = 0
        self._towed = 0
        self.final: RunSummary | None = None

    @property
    def snapshots(self) -> tuple[MetricSnapshot, ...]:
        """Per-junction samples so far."""
        return tuple(self._snapshots)

    @property
    def decisions(self) -> tuple[PhaseDecisionLog, ...]:
        """Every controller decision so far."""
        return tuple(self._decisions)

    def on_step(self, snapshot: StepSnapshot) -> None:
        """Accumulate completed trips and E1 counts; sample queues on the interval."""
        self._entered += snapshot.departed
        self._on_map = snapshot.running
        self._towed += snapshot.towed
        for trip in snapshot.completed:
            self._trips += 1
            self._wait_sum += trip.waiting_sec
            self._travel_sum += trip.travel_time_sec
            self._trip_log.append(
                TripSample(trip.arrival_sec, trip.waiting_sec, trip.travel_time_sec)
            )
        for tls, state in snapshot.junctions.items():
            counted = sum(v for a, v in state.arrivals.items() if a not in self._excluded)
            self._throughput[tls] = self._throughput.get(tls, 0) + counted
        t = int(snapshot.time_sec)
        if t < self._next_sample:
            return
        for tls, state in snapshot.junctions.items():
            queues = {a: q for a, q in state.queues.items() if a not in self._excluded}
            queued = sum(queues.values())
            # queue-weighted mean of the approaches' mean waiting times
            wait = (
                sum(state.waits.get(a, 0.0) * q for a, q in queues.items()) / queued
                if queued
                else 0.0
            )
            self._snapshots.append(
                MetricSnapshot(t, tls, queued, round(wait, 2), self._throughput.get(tls, 0))
            )
            self._throughput[tls] = 0
        self._next_sample = t + self.snapshot_interval_sec

    def on_decision(self, log: PhaseDecisionLog) -> None:
        """Keep the audit trail."""
        self._decisions.append(log)

    @property
    def incident_events(self) -> tuple[IncidentEvent, ...]:
        """Every incident start and end, in order."""
        return tuple(self._incidents)

    def on_incident_started(self, event: IncidentEvent) -> None:
        """Remember the start."""
        self._incidents.append(event)

    def on_incident_ended(self, event: IncidentEvent) -> None:
        """Remember the end."""
        self._incidents.append(event)

    def impacts(self) -> tuple[IncidentImpact, ...]:
        """Before / during / after figures of every incident that started and ended."""
        queues: dict[float, int] = {}  # sample time -> queued vehicles in the whole network
        for s in self._snapshots:
            queues[s.sim_time_sec] = queues.get(s.sim_time_sec, 0) + s.queue_length
        started: dict[IncidentId, float] = {}
        result = []
        for event in self._incidents:
            key = event.incident.incident_id
            if event.state == "applied":
                started[key] = event.time_sec
            elif key in started:
                result.append(
                    impact_of(
                        key, started.pop(key), event.time_sec, self._trip_log, list(queues.items())
                    )
                )
        return tuple(result)

    def on_run_end(self, summary: RunSummary) -> None:
        """Remember the final summary."""
        self.final = summary

    def summary(self, duration_sec: int) -> RunSummary:
        """Run-level results over ``duration_sec`` simulated seconds."""
        n = self._trips
        queues = [s.queue_length for s in self._snapshots]
        # SC: casting / promotion — int / int and float / int both promote to float in Python 3
        # (Java would need an explicit (double) cast to avoid integer division).
        return RunSummary(
            avg_waiting_time_sec=round(self._wait_sum / n, 2) if n else 0.0,
            avg_queue_length=round(sum(queues) / len(queues), 2) if queues else 0.0,
            max_queue_length=max(queues, default=0),
            avg_travel_time_sec=round(self._travel_sum / n, 2) if n else 0.0,
            throughput_veh=round(n * SECONDS_PER_HOUR / duration_sec),
            vehicles_completed=n,
            duration_sec=duration_sec,
            vehicles_entered=self._entered,
            vehicles_on_map=self._on_map,
            vehicles_towed=self._towed,
        )
