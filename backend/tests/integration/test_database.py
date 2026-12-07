"""Migrations, constraints, cascades, repositories and seeding on a real PostgreSQL."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from alembic import command
from pydantic import SecretStr
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from synchro.config import Settings
from synchro.domain.entities import (
    ENTITIES,
    Base,
    ComparisonResult,
    Incident,
    MetricSnapshot,
    PhaseDecisionLog,
    RoadNetwork,
    RunSummary,
    Scenario,
    SimulationRun,
    User,
)
from synchro.domain.enums import ControlMode, DemandType, IncidentType, Role, RunSpeed, RunStatus
from synchro.errors import DomainValidationError, NotFoundError
from synchro.repositories.base import BaseRepository
from synchro.repositories.database import Database
from synchro.repositories.entity_repositories import (
    ComparisonRepository,
    DecisionRepository,
    IncidentRepository,
    MetricRepository,
    NetworkRepository,
    RunRepository,
    ScenarioRepository,
    UserRepository,
)
from synchro.services.seed_service import SeedService
from tests.db import alembic_config, create_database, database_url

pytestmark = [pytest.mark.db, pytest.mark.integration]


def seed_settings(settings: Settings) -> Settings:
    return settings.model_copy(
        update={
            "bcrypt_rounds": 4,
            "seed_admin_username": "boss",
            "seed_admin_password": SecretStr("boss-password"),
            "seed_analyst_username": "ana",
            "seed_analyst_password": SecretStr("ana-password"),
            "seed_viewer_username": "vic",
            "seed_viewer_password": SecretStr("vic-password"),
        }
    )


@pytest.fixture
def seeded(db_session: Session, settings: Settings) -> Session:
    SeedService(db_session, seed_settings(settings)).run()
    db_session.commit()
    return db_session


def new_run(session: Session, mode: ControlMode, status: RunStatus, scenario_id: int = 1) -> int:
    run = RunRepository(session).add(
        SimulationRun(scenario_id=scenario_id, control_mode=mode, status=status, speed=RunSpeed.MAX)
    )
    return run.id


# ------------------------------------------------------------------------------- migrations
@pytest.fixture
def migration_db() -> Iterator[str]:
    url = database_url("synchro_migration_test")
    create_database(url, fresh=True)
    yield url


def _tables(url: str) -> set[str]:
    database = Database(url)
    try:
        return set(inspect(database.engine).get_table_names())
    finally:
        database.dispose()


def test_upgrade_from_empty_downgrade_and_upgrade_again(migration_db: str) -> None:
    config = alembic_config(migration_db)
    assert _tables(migration_db) == set()
    command.upgrade(config, "head")
    expected = {entity.__tablename__ for entity in ENTITIES}
    assert len(expected) == 15
    assert _tables(migration_db) == expected | {"alembic_version"}
    command.downgrade(config, "base")
    assert _tables(migration_db) == {"alembic_version"}
    command.upgrade(config, "head")
    command.check(config)  # raises if the models and the migrations disagree


# ------------------------------------------------------------------------------- constraints
def test_incident_belongs_to_exactly_one_of_scenario_or_run(seeded: Session) -> None:
    for owner in (
        {},
        {"scenario_id": 1, "run_id": new_run(seeded, ControlMode.ADAPTIVE, RunStatus.QUEUED)},
    ):
        with pytest.raises(IntegrityError, match="scenario_xor_run"):
            with seeded.begin_nested():
                IncidentRepository(seeded).add(
                    Incident(
                        type=IncidentType.ROAD_BLOCKAGE,
                        target_edge_id="e",
                        start_at_sec=0,
                        duration_sec=10,
                        **owner,
                    )
                )


@pytest.mark.parametrize(
    ("column", "value", "constraint"),
    [
        ("duration_sec", "0", "ck_scenarios_duration_positive"),
        ("random_seed", "-1", "ck_scenarios_seed_not_negative"),
        ("demand_type", "'NIGHT'", "ck_scenarios_demand_type"),
    ],
)
def test_database_rejects_bad_scenarios(
    seeded: Session, column: str, value: str, constraint: str
) -> None:
    update = text(f"UPDATE scenarios SET {column} = {value} WHERE id = 1")
    with pytest.raises(IntegrityError, match=constraint), seeded.begin_nested():
        seeded.execute(update)


def test_cascades_restrict_and_set_null(seeded: Session) -> None:
    users = UserRepository(seeded)
    ana = users.find_by_username("ana")
    assert ana is not None
    scenario = ScenarioRepository(seeded).require(1)
    scenario.created_by_id = ana.id
    run_id = new_run(seeded, ControlMode.ADAPTIVE, RunStatus.COMPLETED)
    other = new_run(seeded, ControlMode.FIXED_TIMER, RunStatus.COMPLETED)
    junction = next(iter(NetworkRepository(seeded).junction_ids(1).values()))
    MetricRepository(seeded).bulk_insert(
        [
            {
                "run_id": run_id,
                "junction_id": junction,
                "sim_time_sec": 10,
                "queue_length": 3,
                "avg_waiting_time_sec": 1.5,
                "throughput_veh": 2,
            }
        ]
    )
    DecisionRepository(seeded).bulk_insert(
        [
            {
                "run_id": run_id,
                "junction_id": junction,
                "sim_time_sec": 5,
                "action": "HOLD",
                "from_phase": 0,
                "to_phase": 0,
                "green_sec": 5.0,
                "reason": "why",
            }
        ]
    )
    RunRepository(seeded).save_summary(
        RunSummary(
            run_id=run_id,
            avg_waiting_time_sec=1,
            avg_queue_length=1,
            max_queue_length=1,
            avg_travel_time_sec=1,
            throughput_veh=1,
            vehicles_completed=1,
            duration_sec=60,
        )
    )
    ComparisonRepository(seeded).add(
        ComparisonResult(
            adaptive_run_id=run_id,
            baseline_run_id=other,
            waiting_time_change_pct=-1.0,
            queue_change_pct=None,
            travel_time_change_pct=0.0,
            throughput_change_pct=0.0,
        )
    )
    seeded.commit()

    # RESTRICT: a scenario with runs cannot disappear
    with pytest.raises(IntegrityError):
        with seeded.begin_nested():
            seeded.execute(text("DELETE FROM scenarios WHERE id = 1"))
    # SET NULL: deleting a user keeps their scenario
    users.delete(ana.id)
    seeded.commit()
    seeded.expire_all()
    assert ScenarioRepository(seeded).require(1).created_by_id is None
    # CASCADE: a run takes its metrics, decisions, summary and comparisons with it
    RunRepository(seeded).delete(run_id)
    seeded.commit()
    assert MetricRepository(seeded).count() == 0
    assert DecisionRepository(seeded).count() == 0
    assert seeded.scalar(text("SELECT count(*) FROM run_summaries")) == 0
    assert ComparisonRepository(seeded).count() == 0


# ------------------------------------------------------------------------------- repositories
def test_base_repository_is_abstract(db_session: Session) -> None:
    with pytest.raises(TypeError, match="abstract"):
        BaseRepository(db_session)  # type: ignore[abstract]


def test_generic_crud(db_session: Session) -> None:
    users = UserRepository(db_session)
    created = users.add(User(username="u1", password_hash="h", role=Role.VIEWER))
    users.add(User(username="u2", password_hash="h", role=Role.ADMIN))
    found: User | None = users.get(created.id)  # no cast: the repository's type parameter
    assert found is created and found.created_at is not None
    assert users.count() == 2 and users.count_role(Role.ADMIN) == 1
    assert [u.username for u in users.list(limit=1, offset=1)] == ["u2"]
    assert [u.username for u in users.list(User.role == Role.VIEWER)] == ["u1"]
    assert users.delete(created.id) is True
    assert users.delete(created.id) is False
    with pytest.raises(NotFoundError, match="User"):
        users.require(created.id)


def test_username_is_unique(db_session: Session) -> None:
    users = UserRepository(db_session)
    users.add(User(username="same", password_hash="h", role=Role.VIEWER))
    with pytest.raises(IntegrityError):
        users.add(User(username="same", password_hash="h", role=Role.VIEWER))


def test_find_baseline(seeded: Session) -> None:
    runs = RunRepository(seeded)
    seed = ScenarioRepository(seeded).require(1).random_seed
    assert runs.find_baseline(1, seed) is None
    new_run(seeded, ControlMode.FIXED_TIMER, RunStatus.COMPLETED)
    newest = new_run(seeded, ControlMode.FIXED_TIMER, RunStatus.COMPLETED)
    new_run(seeded, ControlMode.FIXED_TIMER, RunStatus.FAILED)
    new_run(seeded, ControlMode.ADAPTIVE, RunStatus.COMPLETED)
    new_run(seeded, ControlMode.FIXED_TIMER, RunStatus.COMPLETED, scenario_id=2)
    found = runs.find_baseline(1, seed)
    assert found is not None and found.id == newest
    assert runs.find_baseline(1, seed + 1) is None
    assert runs.has_runs(1) and not runs.has_runs(3)
    assert [r.control_mode for r in runs.active()] == []


# ------------------------------------------------------------------------------- seeding
def test_seed_is_complete_and_idempotent(db_session: Session, settings: Settings) -> None:
    service = SeedService(db_session, seed_settings(settings))
    first = service.run()
    db_session.commit()
    assert (first.users, first.networks, first.scenarios) == (3, 3, 12)
    again = service.run()
    assert (again.users, again.networks, again.scenarios) == (0, 0, 0)

    ana = UserRepository(db_session).find_by_username("ana")
    assert ana is not None and ana.role is Role.ANALYST
    assert "ana-password" not in ana.password_hash and ana.password_hash.startswith("$2")
    town = NetworkRepository(db_session).find_by_name("synchro_town")
    assert town is not None
    names = {j.sumo_tls_id: j for j in town.junctions}
    assert names["J2"].name == "School Chowk"
    assert {a.direction for a in names["J2"].approaches} == {"N", "E", "S", "W"}
    plan = names["J2"].signal_plan
    assert plan is not None and plan.cycle_length_sec == 110  # 40+40+15 greens + 3 x 5 s
    assert [p.index for p in plan.phases] == [0, 1, 2]
    assert all("G" in p.state_string for p in plan.phases)
    assert len(town.road_links) == 6
    scenarios = ScenarioRepository(db_session).list()
    assert {s.demand_type for s in scenarios} == set(DemandType)


def test_seed_needs_credentials_from_the_environment(
    db_session: Session, settings: Settings
) -> None:
    missing = settings.model_copy(update={"seed_admin_password": None})
    with pytest.raises(DomainValidationError, match="SEED_ADMIN"):
        SeedService(db_session, missing).run()


def test_all_entities_have_tables() -> None:
    assert {e.__tablename__ for e in ENTITIES} == set(Base.metadata.tables)
    assert {RoadNetwork, Scenario, MetricSnapshot, PhaseDecisionLog} <= set(ENTITIES)


def test_demo_seed_adds_three_scenarios_once(db_session: Session, settings: Settings) -> None:
    first = SeedService(db_session, seed_settings(settings)).run(demo=True)
    again = SeedService(db_session, seed_settings(settings)).run(demo=True)
    assert (first.scenarios, again.scenarios) == (15, 0)
    demos = [s for s in ScenarioRepository(db_session).list() if s.name.startswith("Demo ")]
    assert {(s.network.name, s.demand_type, s.random_seed) for s in demos} == {
        ("synchro_town", DemandType.RUSH_HOUR, 2026),
        ("synchro_town", DemandType.SCHOOL_DISMISSAL, 2026),
        ("murree_road", DemandType.RUSH_HOUR, 2026),
    }
    (ambulance,) = [i for s in demos for i in s.incidents]
    assert (ambulance.type, ambulance.start_at_sec) == (IncidentType.EMERGENCY_VEHICLE, 120)
