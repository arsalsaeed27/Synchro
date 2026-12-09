"""The typed repositories of ARCHITECTURE.md §4."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import insert, select

from synchro.domain.entities import (
    ComparisonResult,
    Incident,
    Junction,
    MetricSnapshot,
    PhaseDecisionLog,
    RoadNetwork,
    RunSummary,
    Scenario,
    SimulationRun,
    User,
)
from synchro.domain.enums import ControlMode, Role, RunStatus, Weather
from synchro.repositories.base import BaseRepository

ACTIVE_STATUSES = (RunStatus.QUEUED, RunStatus.RUNNING)


class UserRepository(BaseRepository[User]):
    """Users."""

    @property
    def model(self) -> type[User]:
        return User

    def find_by_username(self, username: str) -> User | None:
        """Exact, case-sensitive lookup."""
        return self.session.scalar(select(User).where(User.username == username))

    def count_role(self, role: Role) -> int:
        """How many users have this role."""
        return self.count(User.role == role)


class NetworkRepository(BaseRepository[RoadNetwork]):
    """Road networks and their junctions."""

    @property
    def model(self) -> type[RoadNetwork]:
        return RoadNetwork

    def find_by_name(self, name: str) -> RoadNetwork | None:
        """The network called ``name``."""
        return self.session.scalar(select(RoadNetwork).where(RoadNetwork.name == name))

    def junction_ids(self, network_id: int) -> dict[str, int]:
        """Database id of every junction of a network, keyed by SUMO traffic-light id."""
        rows = self.session.execute(
            select(Junction.sumo_tls_id, Junction.id).where(Junction.network_id == network_id)
        )
        return {tls: junction_id for tls, junction_id in rows}


class ScenarioRepository(BaseRepository[Scenario]):
    """Scenarios."""

    @property
    def model(self) -> type[Scenario]:
        return Scenario

    def find_by_name(self, network_id: int, name: str) -> Scenario | None:
        """First scenario of a network with this name (used to keep seeding idempotent)."""
        return self.session.scalar(
            select(Scenario)
            .where(Scenario.network_id == network_id, Scenario.name == name)
            .order_by(Scenario.id)
            .limit(1)
        )


class RunRepository(BaseRepository[SimulationRun]):
    """Simulation runs and their summaries."""

    @property
    def model(self) -> type[SimulationRun]:
        return SimulationRun

    def active(self) -> Sequence[SimulationRun]:
        """Runs that are queued or running."""
        return self.list(SimulationRun.status.in_(ACTIVE_STATUSES))

    def has_runs(self, scenario_id: int) -> bool:
        """Whether any run executed this scenario."""
        return self.count(SimulationRun.scenario_id == scenario_id) > 0

    def find_baseline(
        self,
        scenario_id: int,
        seed: int,
        mode: ControlMode = ControlMode.FIXED_TIMER,
        statuses: Sequence[RunStatus] = (RunStatus.COMPLETED,),
        auto_incidents: bool = False,
        weather: Weather = Weather.CLEAR,
    ) -> SimulationRun | None:
        """Newest run of the same scenario and seed with the given mode (Phase 2 findBaseline)."""
        return self.session.scalar(
            select(SimulationRun)
            .join(Scenario, SimulationRun.scenario_id == Scenario.id)
            .where(
                SimulationRun.scenario_id == scenario_id,
                Scenario.random_seed == seed,
                SimulationRun.control_mode == mode,
                SimulationRun.status.in_(statuses),
                # a run with disruption is only comparable with one that had the same
                SimulationRun.auto_incidents == auto_incidents,
                SimulationRun.weather == weather,
            )
            .order_by(SimulationRun.id.desc())
            .limit(1)
        )

    def save_summary(self, summary: RunSummary) -> None:
        """Store the final results of a run."""
        self.session.add(summary)
        self.session.flush()


class MetricRepository(BaseRepository[MetricSnapshot]):
    """Metric samples."""

    @property
    def model(self) -> type[MetricSnapshot]:
        return MetricSnapshot

    def bulk_insert(self, rows: Sequence[dict[str, object]]) -> None:
        """Insert many samples with one statement."""
        if rows:
            self.session.execute(insert(MetricSnapshot), list(rows))


class DecisionRepository(BaseRepository[PhaseDecisionLog]):
    """Controller decision logs."""

    @property
    def model(self) -> type[PhaseDecisionLog]:
        return PhaseDecisionLog

    def bulk_insert(self, rows: Sequence[dict[str, object]]) -> None:
        """Insert many decisions with one statement."""
        if rows:
            self.session.execute(insert(PhaseDecisionLog), list(rows))


class IncidentRepository(BaseRepository[Incident]):
    """Incidents of scenarios and runs."""

    @property
    def model(self) -> type[Incident]:
        return Incident

    def of_run(self, run_id: int) -> Sequence[Incident]:
        """Every incident of a run."""
        return self.list(Incident.run_id == run_id)


class ComparisonRepository(BaseRepository[ComparisonResult]):
    """Stored comparisons."""

    @property
    def model(self) -> type[ComparisonResult]:
        return ComparisonResult

    def find_pair(self, adaptive_run_id: int, baseline_run_id: int) -> ComparisonResult | None:
        """The comparison of exactly these two runs."""
        return self.session.scalar(
            select(ComparisonResult).where(
                ComparisonResult.adaptive_run_id == adaptive_run_id,
                ComparisonResult.baseline_run_id == baseline_run_id,
            )
        )
