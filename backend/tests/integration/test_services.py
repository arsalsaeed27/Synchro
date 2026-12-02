"""The service layer on its own (no HTTP): rules that decide what may happen."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from synchro.config import Settings
from synchro.domain.entities import SimulationRun
from synchro.domain.enums import ControlMode, DemandType, IncidentType, Role, RunSpeed, RunStatus
from synchro.errors import (
    CapacityExceededError,
    ConflictError,
    RunNotActiveError,
    UsernameTakenError,
)
from synchro.ids import RunId
from synchro.repositories import entity_repositories as repos
from synchro.repositories.database import Database
from synchro.runtime.messages import ChangeSpeed, InjectIncident, PauseRun
from synchro.security.passwords import PasswordHasher
from synchro.services.incident_rules import IncidentData
from synchro.services.network_service import NetworkService
from synchro.services.scenario_service import ScenarioInput, ScenarioService
from synchro.services.simulation_service import IncidentService, SimulationService
from synchro.services.user_service import UserService
from tests.api_support import api_settings, seed
from tests.fakes.fake_launcher import FakeLauncher

pytestmark = [pytest.mark.db, pytest.mark.integration]

TOWN, RUSH = 2, 6  # seeded ids
CLOSURE = IncidentData(IncidentType.LANE_CLOSURE, "eb_j2_u", 100, 120)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return api_settings(tmp_path)


@pytest.fixture
def session(database: Database, settings: Settings) -> Iterator[Session]:
    seed(database, settings)
    session = database.new_session()
    try:
        yield session
    finally:
        session.close()


def scenarios(session: Session, settings: Settings) -> ScenarioService:
    networks = NetworkService(repos.NetworkRepository(session), settings)
    return ScenarioService(
        repos.ScenarioRepository(session), repos.RunRepository(session), networks, settings
    )


def simulations(session: Session, settings: Settings, launcher: FakeLauncher) -> SimulationService:
    return SimulationService(
        repos.RunRepository(session),
        repos.ScenarioRepository(session),
        repos.IncidentRepository(session),
        repos.DecisionRepository(session),
        repos.MetricRepository(session),
        launcher,
        settings,
    )


def incidents(session: Session, settings: Settings, launcher: FakeLauncher) -> IncidentService:
    return IncidentService(
        repos.RunRepository(session),
        repos.IncidentRepository(session),
        NetworkService(repos.NetworkRepository(session), settings),
        launcher,
        settings,
    )


def test_user_rules(session: Session) -> None:
    users = UserService(repos.UserRepository(session), PasswordHasher(4))
    page, total = users.list(10, 0)
    admin = next(u for u in page if u.role is Role.ADMIN)
    assert total == 3
    with pytest.raises(UsernameTakenError):
        users.create(admin.username, "long enough password", Role.VIEWER)
    with pytest.raises(ConflictError):
        users.assign_role(admin.id, Role.VIEWER)
    with pytest.raises(ConflictError):
        users.delete(admin.id)
    other = users.create("second", "long enough password", Role.VIEWER)
    assert other.password_hash != "long enough password"
    users.assign_role(other.id, Role.ADMIN)
    users.delete(admin.id)  # no longer the only one
    assert users.list(10, 0)[1] == 3


def test_scenario_life_cycle_and_the_rule_for_used_ones(
    session: Session, settings: Settings
) -> None:
    service = scenarios(session, settings)
    data = ScenarioInput("Mine", TOWN, DemandType.ROUTINE, 600, 5, incidents=(CLOSURE,))
    created = service.create(data, None)
    assert created.incidents[0].lane_index == 0 and created.vehicle_mix["car"] > 0
    overlapping = IncidentData(IncidentType.ROAD_BLOCKAGE, "eb_j2_u", 150, 60)
    with pytest.raises(ConflictError):
        service.update(created.id, {"incidents": (CLOSURE, overlapping)})
    assert service.update(created.id, {"name": " Renamed "}).name == "Renamed"
    assert len(service.get(created.id).incidents) == 1  # untouched by a rename

    simulations(session, settings, FakeLauncher()).start_run(
        created.id, ControlMode.ADAPTIVE, RunSpeed.MAX, None
    )
    with pytest.raises(ConflictError):
        service.update(created.id, {"name": "x"})
    with pytest.raises(ConflictError):
        service.delete(created.id)


def test_start_copies_incidents_and_builds_the_job(session: Session, settings: Settings) -> None:
    created = scenarios(session, settings).create(
        ScenarioInput("Mine", TOWN, DemandType.ROUTINE, 600, 5, incidents=(CLOSURE,)), None
    )
    launcher = FakeLauncher()
    service = simulations(session, settings, launcher)
    first = service.start_run(created.id, ControlMode.FIXED_TIMER, RunSpeed.X3, None)
    second = service.start_run(created.id, ControlMode.ADAPTIVE, RunSpeed.MAX, None)
    jobs = [launcher.jobs[RunId(r.id)] for r in (first, second)]
    assert jobs[0].mode is ControlMode.FIXED_TIMER and jobs[0].speed is RunSpeed.X3
    # each run owns its copy, so applied and cleared times cannot get mixed up
    assert jobs[0].incidents[0].incident_id != jobs[1].incidents[0].incident_id
    assert len(repos.IncidentRepository(session).of_run(first.id)) == 1


def test_a_refused_or_failed_start(session: Session, settings: Settings) -> None:
    full = simulations(session, settings, FakeLauncher(capacity=0))
    with pytest.raises(CapacityExceededError):
        full.start_run(RUSH, ControlMode.ADAPTIVE, RunSpeed.MAX, None)
    assert repos.RunRepository(session).count() == 0

    launcher = FakeLauncher()
    launcher.fail_launch = True
    with pytest.raises(OSError, match="no process"):
        simulations(session, settings, launcher).start_run(
            RUSH, ControlMode.ADAPTIVE, RunSpeed.MAX, None
        )
    (run,) = repos.RunRepository(session).list()
    assert run.status is RunStatus.FAILED and not launcher.reserved


def running(session: Session, settings: Settings, launcher: FakeLauncher) -> SimulationRun:
    run = simulations(session, settings, launcher).start_run(
        RUSH, ControlMode.ADAPTIVE, RunSpeed.MAX, None
    )
    run.status, run.sim_time_sec = RunStatus.RUNNING, 200
    session.commit()
    return run


def test_control_sends_commands(session: Session, settings: Settings) -> None:
    launcher = FakeLauncher()
    run = running(session, settings, launcher)
    service = simulations(session, settings, launcher)
    service.control(run.id, paused=True, speed=RunSpeed.X6)
    assert [type(c) for _, c in launcher.commands] == [ChangeSpeed, PauseRun]
    assert run.paused and run.speed is RunSpeed.X6
    launcher.finish(RunId(run.id))
    with pytest.raises(RunNotActiveError):
        service.stop_run(run.id)


def test_live_incidents(session: Session, settings: Settings) -> None:
    launcher = FakeLauncher()
    run = running(session, settings, launcher)
    service = incidents(session, settings, launcher)
    request = IncidentData(IncidentType.LANE_CLOSURE, "eb_j2_u", 0, 60)
    row = service.inject(run.id, request)
    assert row.start_at_sec == 200  # "now", not the past
    assert isinstance(launcher.commands[-1][1], InjectIncident)
    with pytest.raises(ConflictError):
        service.inject(run.id, IncidentData(IncidentType.ROAD_BLOCKAGE, "eb_j2_u", 0, 60))
    cleared = service.clear(row.id)
    assert cleared.cleared_at == 200  # never applied by a worker, so closed here
    with pytest.raises(RunNotActiveError):
        service.clear(row.id)
