"""The 15 persistent entities of the Phase 2 domain model (ARCHITECTURE.md §1), SQLAlchemy 2.0.

Attributes are typed with ``Mapped[...]`` so mypy checks every access. Composition in the diagram is
``ON DELETE CASCADE``; plain references to something that must not vanish under a result are
``RESTRICT``; "who did it" references are ``SET NULL`` so that deleting a user keeps the history.

SC: mutability — entities are MUTABLE objects whose changes are persisted (a run's status moves
QUEUED → RUNNING → COMPLETED); the value objects and API DTOs that carry data around are frozen.
(Java: JPA @Entity with setters vs record DTOs.)
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from synchro.domain.enums import (
    ControlMode,
    DemandType,
    DetectorType,
    IncidentType,
    Role,
    RunSpeed,
    RunStatus,
    Weather,
)
from synchro.domain.weather import WeatherSetting

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Declarative base; every entity has an integer primary key ``id``."""

    metadata = MetaData(naming_convention=NAMING)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)


def _enum(cls: type[StrEnum], name: str) -> Enum:
    """Store a StrEnum as its value in a VARCHAR with a CHECK constraint."""
    return Enum(
        cls,
        name=name,
        native_enum=False,
        length=32,
        create_constraint=True,
        values_callable=lambda members: [str(m.value) for m in members],
    )


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class User(Base):
    """Someone who may sign in."""

    __tablename__ = "users"

    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(_enum(Role, "role"))
    created_at: Mapped[datetime] = _created_at()


class RoadNetwork(Base):
    """A SUMO network that can be viewed, and simulated if its metadata exists."""

    __tablename__ = "road_networks"

    name: Mapped[str] = mapped_column(String(64), unique=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    net_file_path: Mapped[str] = mapped_column(String(500))
    simulatable: Mapped[bool] = mapped_column(Boolean, default=True)

    junctions: Mapped[list[Junction]] = relationship(
        back_populates="network", cascade="all, delete-orphan", passive_deletes=True
    )
    road_links: Mapped[list[RoadLink]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True
    )


class Junction(Base):
    """A signalised junction of a network."""

    __tablename__ = "junctions"
    __table_args__ = (UniqueConstraint("network_id", "sumo_tls_id", name="uq_junctions_tls"),)

    network_id: Mapped[int] = mapped_column(ForeignKey("road_networks.id", ondelete="CASCADE"))
    sumo_tls_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(120))

    network: Mapped[RoadNetwork] = relationship(back_populates="junctions")
    approaches: Mapped[list[Approach]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="Approach.direction"
    )
    signal_plan: Mapped[SignalPlan | None] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, uselist=False
    )


class RoadLink(Base):
    """The road from one signal to the next."""

    __tablename__ = "road_links"
    __table_args__ = (
        CheckConstraint("length_m > 0", name="length_positive"),
        CheckConstraint("capacity_veh > 0", name="capacity_positive"),
    )

    network_id: Mapped[int] = mapped_column(
        ForeignKey("road_networks.id", ondelete="CASCADE"), index=True
    )
    from_junction_id: Mapped[int] = mapped_column(ForeignKey("junctions.id", ondelete="CASCADE"))
    to_junction_id: Mapped[int] = mapped_column(ForeignKey("junctions.id", ondelete="CASCADE"))
    sumo_edge_id: Mapped[str] = mapped_column(String(64))
    length_m: Mapped[float] = mapped_column(Float)
    capacity_veh: Mapped[int] = mapped_column(Integer)


class Approach(Base):
    """A vehicle arm of a junction."""

    __tablename__ = "approaches"
    __table_args__ = (
        UniqueConstraint("junction_id", "direction", name="uq_approaches_direction"),
        CheckConstraint("lanes > 0", name="lanes_positive"),
    )

    junction_id: Mapped[int] = mapped_column(ForeignKey("junctions.id", ondelete="CASCADE"))
    direction: Mapped[str] = mapped_column(String(8))
    lanes: Mapped[int] = mapped_column(Integer)
    capacity_vph: Mapped[int] = mapped_column(Integer)

    detectors: Mapped[list[Detector]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True
    )


class Detector(Base):
    """An E1 or E2 detector on an approach."""

    __tablename__ = "detectors"

    approach_id: Mapped[int] = mapped_column(
        ForeignKey("approaches.id", ondelete="CASCADE"), index=True
    )
    sumo_detector_id: Mapped[str] = mapped_column(String(120))
    type: Mapped[DetectorType] = mapped_column(_enum(DetectorType, "detector_type"))


class SignalPlan(Base):
    """The pre-timed plan of a junction."""

    __tablename__ = "signal_plans"

    junction_id: Mapped[int] = mapped_column(
        ForeignKey("junctions.id", ondelete="CASCADE"), unique=True
    )
    cycle_length_sec: Mapped[int] = mapped_column(Integer)

    phases: Mapped[list[SignalPhase]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="SignalPhase.index"
    )


class SignalPhase(Base):
    """One green phase of a signal plan."""

    __tablename__ = "signal_phases"
    __table_args__ = (
        UniqueConstraint("plan_id", "phase_index", name="uq_signal_phases_index"),
        CheckConstraint("min_green_sec > 0 AND max_green_sec >= min_green_sec", name="green_range"),
    )

    plan_id: Mapped[int] = mapped_column(ForeignKey("signal_plans.id", ondelete="CASCADE"))
    index: Mapped[int] = mapped_column("phase_index", Integer)
    state_string: Mapped[str] = mapped_column(String(128))
    min_green_sec: Mapped[int] = mapped_column(Integer)
    max_green_sec: Mapped[int] = mapped_column(Integer)


class Scenario(Base):
    """A repeatable traffic situation on one network."""

    __tablename__ = "scenarios"
    __table_args__ = (
        CheckConstraint("duration_sec > 0", name="duration_positive"),
        CheckConstraint("random_seed >= 0", name="seed_not_negative"),
    )

    name: Mapped[str] = mapped_column(String(120))
    network_id: Mapped[int] = mapped_column(
        ForeignKey("road_networks.id", ondelete="RESTRICT"), index=True
    )
    demand_type: Mapped[DemandType] = mapped_column(_enum(DemandType, "demand_type"))
    duration_sec: Mapped[int] = mapped_column(Integer)
    random_seed: Mapped[int] = mapped_column(Integer)
    coordination_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    start_time: Mapped[str] = mapped_column(String(5), default="08:00", server_default="08:00")
    weather_setting: Mapped[WeatherSetting] = mapped_column(
        _enum(WeatherSetting, "weather_setting"),
        default=WeatherSetting.CLEAR,
        server_default="CLEAR",
    )
    vehicle_mix: Mapped[dict[str, float]] = mapped_column(JSON)
    route_file_path: Mapped[str | None] = mapped_column(String(500), default=None)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    created_at: Mapped[datetime] = _created_at()

    network: Mapped[RoadNetwork] = relationship()
    incidents: Mapped[list[Incident]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="Incident.start_at_sec"
    )


class SimulationRun(Base):
    """One execution of a scenario with one control mode."""

    __tablename__ = "simulation_runs"
    __table_args__ = (Index("ix_runs_baseline", "scenario_id", "control_mode", "status"),)

    scenario_id: Mapped[int] = mapped_column(ForeignKey("scenarios.id", ondelete="RESTRICT"))
    control_mode: Mapped[ControlMode] = mapped_column(_enum(ControlMode, "control_mode"))
    status: Mapped[RunStatus] = mapped_column(
        _enum(RunStatus, "run_status"), default=RunStatus.QUEUED, index=True
    )
    speed: Mapped[RunSpeed] = mapped_column(_enum(RunSpeed, "run_speed"), default=RunSpeed.MAX)
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    auto_incidents: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    weather: Mapped[Weather] = mapped_column(
        _enum(Weather, "weather"), default=Weather.CLEAR, server_default="CLEAR"
    )
    start_time: Mapped[str] = mapped_column(String(5), default="08:00", server_default="08:00")
    run_length_sec: Mapped[int | None] = mapped_column(Integer, default=None)
    weather_setting: Mapped[WeatherSetting] = mapped_column(
        _enum(WeatherSetting, "weather_setting"),
        default=WeatherSetting.CLEAR,
        server_default="CLEAR",
    )
    weather_periods: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, server_default=text("'[]'")
    )
    events: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, server_default=text("'[]'")
    )
    sim_time_sec: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, default=None)
    started_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    created_at: Mapped[datetime] = _created_at()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    scenario: Mapped[Scenario] = relationship()
    summary: Mapped[RunSummary | None] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, uselist=False
    )


class MetricSnapshot(Base):
    """Per-junction measurements sampled during a run."""

    __tablename__ = "metric_snapshots"
    __table_args__ = (Index("ix_metric_snapshots_run_time", "run_id", "sim_time_sec"),)

    run_id: Mapped[int] = mapped_column(ForeignKey("simulation_runs.id", ondelete="CASCADE"))
    junction_id: Mapped[int] = mapped_column(ForeignKey("junctions.id", ondelete="CASCADE"))
    sim_time_sec: Mapped[int] = mapped_column(Integer)
    queue_length: Mapped[int] = mapped_column(Integer)
    avg_waiting_time_sec: Mapped[float] = mapped_column(Float)
    throughput_veh: Mapped[int] = mapped_column(Integer)


class PhaseDecisionLog(Base):
    """One controller decision with its human-readable reason."""

    __tablename__ = "phase_decision_logs"
    __table_args__ = (Index("ix_decisions_run_time", "run_id", "sim_time_sec"),)

    run_id: Mapped[int] = mapped_column(ForeignKey("simulation_runs.id", ondelete="CASCADE"))
    junction_id: Mapped[int] = mapped_column(ForeignKey("junctions.id", ondelete="CASCADE"))
    sim_time_sec: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(8))
    from_phase: Mapped[int] = mapped_column(Integer)
    to_phase: Mapped[int] = mapped_column(Integer)
    green_sec: Mapped[float] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(Text)


class RunSummary(Base):
    """Final results of a completed run."""

    __tablename__ = "run_summaries"

    run_id: Mapped[int] = mapped_column(
        ForeignKey("simulation_runs.id", ondelete="CASCADE"), unique=True
    )
    avg_waiting_time_sec: Mapped[float] = mapped_column(Float)
    avg_queue_length: Mapped[float] = mapped_column(Float)
    max_queue_length: Mapped[int] = mapped_column(Integer)
    avg_travel_time_sec: Mapped[float] = mapped_column(Float)
    throughput_veh: Mapped[int] = mapped_column(Integer)
    vehicles_completed: Mapped[int] = mapped_column(Integer)
    duration_sec: Mapped[int] = mapped_column(Integer)
    vehicles_entered: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    vehicles_on_map: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    vehicles_towed: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))


class Incident(Base):
    """A scheduled incident of a scenario, or one in effect during a run (exactly one of the two)."""

    __tablename__ = "incidents"
    __table_args__ = (
        # {xor} of Class Diagram 1, enforced by the database
        CheckConstraint("(scenario_id IS NULL) <> (run_id IS NULL)", name="scenario_xor_run"),
        CheckConstraint("duration_sec > 0", name="duration_positive"),
        CheckConstraint("start_at_sec >= 0", name="start_not_negative"),
    )

    scenario_id: Mapped[int | None] = mapped_column(
        ForeignKey("scenarios.id", ondelete="CASCADE"), default=None, index=True
    )
    run_id: Mapped[int | None] = mapped_column(
        ForeignKey("simulation_runs.id", ondelete="CASCADE"), default=None, index=True
    )
    type: Mapped[IncidentType] = mapped_column(_enum(IncidentType, "incident_type"))
    target_edge_id: Mapped[str] = mapped_column(String(64))
    start_at_sec: Mapped[int] = mapped_column(Integer)
    duration_sec: Mapped[int] = mapped_column(Integer)
    # meaning depends on the type: surge multiplier, or speed limit in km/h; 1.0 otherwise
    severity: Mapped[float] = mapped_column(Float, default=1.0)
    lane_index: Mapped[int | None] = mapped_column(Integer, default=None)
    applied_at: Mapped[int | None] = mapped_column(Integer, default=None)  # simulation seconds
    cleared_at: Mapped[int | None] = mapped_column(Integer, default=None)  # simulation seconds
    rejected_reason: Mapped[str | None] = mapped_column(Text, default=None)
    automatic: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # before / during / after figures (IncidentImpact.to_dict), filled when the run ends
    impact: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)


class ComparisonResult(Base):
    """Adaptive versus fixed-timer for one scenario."""

    __tablename__ = "comparison_results"
    __table_args__ = (
        UniqueConstraint("adaptive_run_id", "baseline_run_id", name="uq_comparisons_runs"),
    )

    adaptive_run_id: Mapped[int] = mapped_column(
        ForeignKey("simulation_runs.id", ondelete="CASCADE")
    )
    baseline_run_id: Mapped[int] = mapped_column(
        ForeignKey("simulation_runs.id", ondelete="CASCADE"), index=True
    )
    # NULL when the baseline value is 0 and the change is therefore undefined
    waiting_time_change_pct: Mapped[float | None] = mapped_column(Float)
    queue_change_pct: Mapped[float | None] = mapped_column(Float)
    travel_time_change_pct: Mapped[float | None] = mapped_column(Float)
    throughput_change_pct: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = _created_at()

    adaptive_run: Mapped[SimulationRun] = relationship(foreign_keys=[adaptive_run_id])
    baseline_run: Mapped[SimulationRun] = relationship(foreign_keys=[baseline_run_id])


ENTITIES: tuple[type[Base], ...] = (
    User,
    RoadNetwork,
    Junction,
    RoadLink,
    Approach,
    Detector,
    SignalPlan,
    SignalPhase,
    Scenario,
    SimulationRun,
    MetricSnapshot,
    PhaseDecisionLog,
    RunSummary,
    Incident,
    ComparisonResult,
)
