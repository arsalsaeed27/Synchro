"""RunPersister: stores what happens during a run, without ever making the stream wait.

SC: Observer — the SimulationManager notifies a list of listeners; this one writes to the database
(Java: a listener registered on the subject).

Every hook only puts a small job on a queue; one writer thread per run applies the jobs in order,
committing a batch at a time. ``close`` returns once everything has been written.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Final

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from synchro.control.live_accidents import LIVE_ID_BASE, LiveCrash
from synchro.domain import entities
from synchro.domain import value_objects as vo
from synchro.domain.enums import ControlMode, RunSpeed, RunStatus
from synchro.domain.incidents import IncidentEvent, RoadWorks
from synchro.ids import IncidentId, RunId, TlsId
from synchro.repositories.database import Database
from synchro.repositories.entity_repositories import (
    DecisionRepository,
    IncidentRepository,
    MetricRepository,
    RunRepository,
)
from synchro.runtime.incident_impact import IncidentImpact
from synchro.runtime.process_events import ProcessRunListener

log = logging.getLogger(__name__)

PROGRESS_INTERVAL_SEC: Final = 1.0
MAX_BATCH: Final = 500
STOPPED_MESSAGE: Final = "Stopped by user"

Job = Callable[[Session], None]


class RunPersister(ProcessRunListener):
    """Database writer for one run."""

    def __init__(
        self,
        database: Database,
        run_id: RunId,
        junction_ids: Mapping[str, int],
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._database = database
        self._run_id = run_id
        self._junctions = dict(junction_ids)
        self._clock = clock
        self._last_progress = float("-inf")
        self._jobs: queue.Queue[Job | None] = queue.Queue()
        self._writer = threading.Thread(
            target=self._write_loop, name=f"persist-run-{run_id}", daemon=True
        )
        self._writer.start()

    # --------------------------------------------------------------------------- writer thread
    def _write_loop(self) -> None:
        finished = False
        while not finished:
            job = self._jobs.get()
            batch: list[Job] = []
            while True:
                if job is None:
                    finished = True
                    break
                batch.append(job)
                if len(batch) >= MAX_BATCH:
                    break
                try:
                    job = self._jobs.get_nowait()
                except queue.Empty:
                    break
            if batch:
                self._commit(batch)

    def _commit(self, batch: Sequence[Job]) -> None:
        try:
            with self._database.session() as session:
                for job in batch:
                    job(session)
        except SQLAlchemyError:
            # one bad row must not lose the rest: apply the jobs one at a time
            log.exception("run %s: batch write failed, retrying one by one", self._run_id)
            for job in batch:
                try:
                    with self._database.session() as session:
                        job(session)
                except SQLAlchemyError:
                    log.exception("run %s: a record could not be saved", self._run_id)

    def close(self) -> None:
        """Write everything still queued, then stop the writer."""
        self._jobs.put(None)
        self._writer.join(timeout=60)

    def _run(self, session: Session) -> entities.SimulationRun:
        return RunRepository(session).require(self._run_id)

    # ----------------------------------------------------------------------- status transitions
    def on_started(self, route_file: str) -> None:
        """QUEUED → RUNNING; remember the generated route file."""

        def job(session: Session) -> None:
            run = self._run(session)
            run.status = RunStatus.RUNNING
            run.started_at = datetime.now(UTC)
            run.scenario.route_file_path = route_file

        self._jobs.put(job)

    def on_run_end(self, summary: vo.RunSummary) -> None:
        """RUNNING → COMPLETED with its RunSummary, in one transaction."""

        def job(session: Session) -> None:
            run = self._run(session)
            run.summary = entities.RunSummary(
                avg_waiting_time_sec=summary.avg_waiting_time_sec,
                avg_queue_length=summary.avg_queue_length,
                max_queue_length=summary.max_queue_length,
                avg_travel_time_sec=summary.avg_travel_time_sec,
                throughput_veh=summary.throughput_veh,
                vehicles_completed=summary.vehicles_completed,
                duration_sec=summary.duration_sec,
                vehicles_entered=summary.vehicles_entered,
                vehicles_on_map=summary.vehicles_on_map,
                vehicles_towed=summary.vehicles_towed,
            )
            run.status = RunStatus.COMPLETED
            run.paused = False
            run.sim_time_sec = summary.duration_sec
            run.ended_at = datetime.now(UTC)

        self._jobs.put(job)

    def _fail(self, message: str, sim_time_sec: int | None = None) -> None:
        def job(session: Session) -> None:
            run = self._run(session)
            run.status = RunStatus.FAILED
            run.paused = False
            run.error_message = message
            run.ended_at = datetime.now(UTC)
            if sim_time_sec is not None:
                run.sim_time_sec = sim_time_sec

        self._jobs.put(job)

    def on_stopped(self, sim_time_sec: int) -> None:
        """A stopped run has no results: FAILED with the reason "Stopped by user"."""
        self._fail(STOPPED_MESSAGE, sim_time_sec)

    def on_failed(self, message: str) -> None:
        """RUNNING → FAILED."""
        self._fail(message)

    def on_state(self, paused: bool, speed: str, sim_time_sec: int) -> None:
        """Mirror pause and speed."""

        def job(session: Session) -> None:
            run = self._run(session)
            run.paused, run.speed, run.sim_time_sec = (paused, RunSpeed(speed), sim_time_sec)

        self._jobs.put(job)

    def on_frame(self, frame: dict[str, object]) -> None:
        """Keep the progress column roughly current (once a second)."""
        now = self._clock()
        if now - self._last_progress < PROGRESS_INTERVAL_SEC:
            return
        self._last_progress = now
        sim_time = int(float(str(frame["t"])))

        def job(session: Session) -> None:
            self._run(session).sim_time_sec = sim_time

        self._jobs.put(job)

    # ------------------------------------------------------------------------------- records
    def on_decision(self, log: vo.PhaseDecisionLog) -> None:
        """Store the decision with its reason."""
        row: dict[str, object] = {
            "run_id": self._run_id,
            "junction_id": self._junctions[log.tls_id],
            "sim_time_sec": log.sim_time_sec,
            "action": log.action,
            "from_phase": log.from_phase,
            "to_phase": log.to_phase,
            "green_sec": log.green_sec,
            "reason": log.reason,
        }
        self._jobs.put(lambda session: DecisionRepository(session).bulk_insert([row]))

    def on_metrics(self, samples: Sequence[vo.MetricSnapshot]) -> None:
        """Store the 10-second metric samples."""
        rows: list[dict[str, object]] = [
            {
                "run_id": self._run_id,
                "junction_id": self._junctions[TlsId(s.tls_id)],
                "sim_time_sec": s.sim_time_sec,
                "queue_length": s.queue_length,
                "avg_waiting_time_sec": s.avg_waiting_time_sec,
                "throughput_veh": s.throughput_veh,
            }
            for s in samples
        ]
        self._jobs.put(lambda session: MetricRepository(session).bulk_insert(rows))

    def _incident(self, incident_id: IncidentId, **values: object) -> None:
        def job(session: Session) -> None:
            row = IncidentRepository(session).require(incident_id)
            for name, value in values.items():
                setattr(row, name, value)

        self._jobs.put(job)

    def on_incident_started(self, event: IncidentEvent) -> None:
        """Record when it took effect (a live incident may start later than first requested)."""
        if isinstance(event.incident, LiveCrash):
            self._crash_event(event.incident, int(event.time_sec), None)
            return
        self._incident(
            event.incident.incident_id,
            start_at_sec=event.incident.start_at_sec,
            applied_at=int(event.time_sec),
        )
        if isinstance(event.incident, RoadWorks):
            self._works_event(event.incident, int(event.time_sec), None)

    def on_incident_ended(self, event: IncidentEvent) -> None:
        """Record when it was cleared."""
        if isinstance(event.incident, LiveCrash):
            self._crash_event(event.incident, None, int(event.time_sec))
            return
        self._incident(event.incident.incident_id, cleared_at=int(event.time_sec))
        if isinstance(event.incident, RoadWorks):
            self._works_event(event.incident, None, int(event.time_sec))

    def _crash_event(self, crash: LiveCrash, start: int | None, end: int | None) -> None:
        """A live accident lives in the run's events: time, road, lane and whether it was seen."""

        def job(session: Session) -> None:
            run = self._run(session)
            others = [e for e in run.events if e.get("incident_id") != crash.incident_id]
            mine = [e for e in run.events if e.get("incident_id") == crash.incident_id]
            entry = (
                mine[0]
                if mine
                else {
                    "type": "ACCIDENT",
                    "incident_id": int(crash.incident_id),
                    "time_sec": start or 0,
                    "edge": crash.target_edge_id,
                    "lane": crash.lane_index,
                    "in_view": crash.in_view,
                }
            )
            run.events = [*others, {**entry, "end_sec": end}]

        self._jobs.put(job)

    def _works_event(self, works: RoadWorks, start: int | None, end: int | None) -> None:
        """One ROAD_WORKS entry in the run's events: added at the start, closed at the end."""

        def job(session: Session) -> None:
            run = self._run(session)
            others = [e for e in run.events if e.get("incident_id") != works.incident_id]
            mine = [e for e in run.events if e.get("incident_id") == works.incident_id]
            entry = (
                mine[0]
                if mine
                else {
                    "type": "ROAD_WORKS",
                    "incident_id": int(works.incident_id),
                    "time_sec": start or 0,
                    "edge": works.target_edge_id,
                    "lane": works.lane_index,
                }
            )
            run.events = [*others, {**entry, "end_sec": end}]

        self._jobs.put(job)

    def on_run_note(self, note: dict[str, object]) -> None:
        """Add the note (ambulance dispatched or arrived) to the run's events."""

        def job(session: Session) -> None:
            run = self._run(session)
            run.events = [*run.events, dict(note)]

        self._jobs.put(job)

    def on_mode_switch(self, time_sec: int, mode: ControlMode) -> None:
        """Add the switch to the run's events."""
        event = {"type": "CONTROL_MODE", "time_sec": time_sec, "mode": mode.value}

        def job(session: Session) -> None:
            run = self._run(session)
            run.events = [*run.events, event]  # a new list, so the change is seen and saved

        self._jobs.put(job)

    def on_incident_impacts(self, impacts: Sequence[IncidentImpact]) -> None:
        """Store each incident's before / during / after figures."""
        for impact in impacts:
            self._incident(impact.incident_id, impact=impact.to_dict())

    def on_rejected(self, incident_id: IncidentId, reason: str) -> None:
        """Record why it never happened, on the incident and in the run's events."""
        if incident_id < LIVE_ID_BASE:  # live accidents have no row of their own
            self._incident(incident_id, rejected_reason=reason)
        event = {"type": "INCIDENT_FAILED", "incident_id": int(incident_id), "reason": reason}

        def job(session: Session) -> None:
            run = self._run(session)
            sim_time = run.sim_time_sec
            run.events = [*run.events, {**event, "time_sec": sim_time}]

        self._jobs.put(job)
