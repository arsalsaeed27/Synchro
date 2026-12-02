"""RunPersister writes every kind of record, in order, on its own thread."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from synchro.domain import value_objects as vo
from synchro.domain.entities import Incident, SimulationRun
from synchro.domain.enums import ControlMode, IncidentType, RunSpeed, RunStatus
from synchro.domain.incidents import IncidentEvent, LaneClosure
from synchro.ids import EdgeId, IncidentId, RunId, TlsId
from synchro.repositories.database import Database
from synchro.repositories.entity_repositories import (
    DecisionRepository,
    IncidentRepository,
    MetricRepository,
    NetworkRepository,
    RunRepository,
    ScenarioRepository,
)
from synchro.runtime.persistence_listener import RunPersister
from tests.api_support import api_settings, seed

pytestmark = [pytest.mark.db, pytest.mark.integration]


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def setup(database: Database, tmp_path: Path) -> tuple[Database, RunId, dict[str, int], int]:
    seed(database, api_settings(tmp_path))
    with database.session() as s:
        run = RunRepository(s).add(
            SimulationRun(
                scenario_id=6,
                control_mode=ControlMode.ADAPTIVE,
                status=RunStatus.QUEUED,
                speed=RunSpeed.MAX,
            )
        )
        incident = IncidentRepository(s).add(
            Incident(
                run_id=run.id,
                type=IncidentType.LANE_CLOSURE,
                target_edge_id="eb_j2_u",
                start_at_sec=0,
                duration_sec=60,
            )
        )
        junctions = NetworkRepository(s).junction_ids(2)
        return database, RunId(run.id), junctions, incident.id


def load(database: Database, run_id: RunId) -> SimulationRun:
    with database.session() as s:
        run = RunRepository(s).require(run_id)
        _ = run.summary
        return run


def test_a_completed_run(setup: tuple[Database, RunId, dict[str, int], int]) -> None:
    database, run_id, junctions, incident_id = setup
    clock = Clock()
    persister = RunPersister(database, run_id, junctions, clock=clock)
    persister.on_started("routes.rou.xml")
    persister.on_frame({"t": 4.0})
    persister.on_frame({"t": 5.0})  # within the same second: not written
    persister.on_state(True, "3x", 6)
    spec = LaneClosure(incident_id=IncidentId(incident_id), target_edge_id=EdgeId("eb_j2_u"))
    persister.on_incident_started(IncidentEvent(7.0, spec, "applied"))
    persister.on_decision(
        vo.PhaseDecisionLog(10, TlsId("J2"), "SWITCH", 0, 1, 12.0, "side road busier")
    )
    persister.on_metrics((vo.MetricSnapshot(10, TlsId("J2"), 4, 3.5, 2),))
    persister.on_incident_ended(IncidentEvent(67.0, spec, "cleared"))
    persister.on_run_end(vo.RunSummary(1.0, 2.0, 3, 4.0, 5, 6, 900))
    persister.close()

    run = load(database, run_id)
    assert run.status is RunStatus.COMPLETED and run.sim_time_sec == 900 and not run.paused
    assert run.speed is RunSpeed.X3 and run.started_at is not None and run.ended_at is not None
    assert run.summary is not None and run.summary.vehicles_completed == 6
    with database.session() as s:
        assert ScenarioRepository(s).require(6).route_file_path == "routes.rou.xml"
        (decision,) = DecisionRepository(s).list()
        assert (decision.reason, decision.junction_id) == ("side road busier", junctions["J2"])
        assert MetricRepository(s).count() == 1
        incident = IncidentRepository(s).require(incident_id)
        assert (incident.applied_at, incident.cleared_at) == (7, 67)
        assert incident.start_at_sec == spec.start_at_sec


@pytest.mark.parametrize(
    ("final", "message", "sim_time"),
    [("on_stopped", "Stopped by user", 42), ("on_failed", "SUMO went away", 0)],
)
def test_stopped_and_failed(
    setup: tuple[Database, RunId, dict[str, int], int], final: str, message: str, sim_time: int
) -> None:
    database, run_id, junctions, incident_id = setup
    persister = RunPersister(database, run_id, junctions)
    persister.on_rejected(IncidentId(incident_id), "no such lane")
    if final == "on_stopped":
        persister.on_stopped(42)
    else:
        persister.on_failed(message)
    persister.close()
    run = load(database, run_id)
    assert (run.status, run.error_message, run.sim_time_sec) == (
        RunStatus.FAILED,
        message,
        sim_time,
    )
    assert run.summary is None
    with database.session() as s:
        assert IncidentRepository(s).require(incident_id).rejected_reason == "no such lane"


def test_a_bad_record_does_not_lose_the_rest(
    setup: tuple[Database, RunId, dict[str, int], int], caplog: pytest.LogCaptureFixture
) -> None:
    database, run_id, junctions, _ = setup
    persister = RunPersister(database, run_id, {**junctions, "ghost": 9999})
    with caplog.at_level(logging.ERROR):
        for tls in ("J1", "ghost", "J2"):  # the middle one violates a foreign key
            persister.on_decision(vo.PhaseDecisionLog(1, TlsId(tls), "HOLD", 0, 0, 1.0, tls))
        persister.close()
    with database.session() as s:
        assert sorted(d.reason for d in DecisionRepository(s).list()) == ["J1", "J2"]
    assert "could not be saved" in caplog.text
