"""Seeding (``python -m synchro.cli seed``): demo users, the built networks and preset scenarios.

Idempotent: whatever already exists is left alone, so it can be run again after pulling changes.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Final

from pydantic import SecretStr
from sqlalchemy.orm import Session

from synchro.config import Settings
from synchro.domain.entities import Scenario, User
from synchro.domain.enums import DemandType, IncidentType, Role
from synchro.domain.network_spec import load_network
from synchro.domain.value_objects import DEFAULT_VEHICLE_MIX
from synchro.errors import DomainValidationError
from synchro.repositories.entity_repositories import (
    NetworkRepository,
    ScenarioRepository,
    UserRepository,
)
from synchro.security.passwords import PasswordHasher
from synchro.services.incident_rules import IncidentData, resolve
from synchro.services.network_records import store_built_network
from synchro.services.scenario_service import incident_row
from synchro.sim.network_facts import network_facts

log = logging.getLogger(__name__)

BUILT_NETWORKS: Final = ("demo_junction", "synchro_town", "murree_road")
DEFAULT_SEED: Final = 2026
DEMO_DURATION_SEC: Final = 900  # SIMULATION.md §3: demo runs are 15 minutes
PRESET_TITLES: Final = {
    DemandType.ROUTINE: "Routine",
    DemandType.RUSH_HOUR: "Rush hour",
    DemandType.SCHOOL_DISMISSAL: "School dismissal",
    DemandType.UNEVEN: "Uneven demand",
}


@dataclass(frozen=True, slots=True)
class DemoScenario:
    """A ready-made scenario for the demonstration (``seed --demo``)."""

    name: str
    network: str
    demand: DemandType
    incidents: tuple[IncidentData, ...] = ()


DEMO_SCENARIOS: Final = (
    DemoScenario(
        "Demo 1: rush hour with ambulance (synchro_town)",
        "synchro_town",
        DemandType.RUSH_HOUR,
        (IncidentData(IncidentType.EMERGENCY_VEHICLE, "eb_p3_j3", 120, 300),),
    ),
    DemoScenario(
        "Demo 2: school dismissal (synchro_town)", "synchro_town", DemandType.SCHOOL_DISMISSAL
    ),
    DemoScenario("Demo 3: rush hour (murree_road)", "murree_road", DemandType.RUSH_HOUR),
)


@dataclass(frozen=True, slots=True)
class SeedReport:
    """How many rows each part created (0 = it was already there)."""

    users: int
    networks: int
    scenarios: int


def _accounts(settings: Settings) -> list[tuple[Role, str, SecretStr]]:
    configured = (
        (Role.ADMIN, settings.seed_admin_username, settings.seed_admin_password),
        (Role.ANALYST, settings.seed_analyst_username, settings.seed_analyst_password),
        (Role.VIEWER, settings.seed_viewer_username, settings.seed_viewer_password),
    )
    accounts = []
    for role, username, password in configured:
        if not username or password is None:
            prefix = f"SEED_{role.value}"
            raise DomainValidationError(
                f"Set {prefix}_USERNAME and {prefix}_PASSWORD in backend/.env (see .env.example)"
            )
        accounts.append((role, username, password))
    return accounts


class SeedService:
    """Creates the default data in one transaction (the caller commits)."""

    def __init__(self, session: Session, settings: Settings) -> None:
        self._settings = settings
        self._users = UserRepository(session)
        self._networks = NetworkRepository(session)
        self._scenarios = ScenarioRepository(session)

    def run(self, *, demo: bool = False) -> SeedReport:
        """Create whatever is missing; with ``demo`` also the demonstration scenarios."""
        users, networks = self._seed_users(), self._seed_networks()
        scenarios = self._seed_scenarios() + (self._seed_demo() if demo else 0)
        return SeedReport(users, networks, scenarios)

    def _seed_demo(self) -> int:
        created = 0
        for item in DEMO_SCENARIOS:
            network = self._networks.find_by_name(item.network)
            assert network is not None  # _seed_networks just ensured it
            if self._scenarios.find_by_name(network.id, item.name) is None:
                self._scenarios.add(
                    Scenario(
                        name=item.name,
                        network_id=network.id,
                        demand_type=item.demand,
                        duration_sec=DEMO_DURATION_SEC,
                        random_seed=DEFAULT_SEED,
                        coordination_enabled=True,
                        vehicle_mix=dict(DEFAULT_VEHICLE_MIX),
                        incidents=[incident_row(resolve(i)) for i in item.incidents],
                    )
                )
                created += 1
        return created

    def _seed_users(self) -> int:
        accounts = _accounts(self._settings)
        hasher = PasswordHasher(self._settings.bcrypt_rounds)
        created = 0
        for role, username, password in accounts:
            if self._users.find_by_username(username) is None:
                self._users.add(
                    User(
                        username=username,
                        password_hash=hasher.hash(password.get_secret_value()),
                        role=role,
                    )
                )
                log.info("created %s user %r", role.value, username)
                created += 1
        return created

    def _seed_networks(self) -> int:
        created = 0
        for name in BUILT_NETWORKS:
            if self._networks.find_by_name(name) is not None:
                continue
            spec = load_network(self._settings.networks_dir, name)
            store_built_network(
                self._networks, spec, network_facts(spec.net_file), self._settings.timing
            )
            log.info("registered network %s", name)
            created += 1
        return created

    def _seed_scenarios(self) -> int:
        created = 0
        for name in BUILT_NETWORKS:
            network = self._networks.find_by_name(name)
            assert network is not None  # _seed_networks just ensured it
            for demand, title in PRESET_TITLES.items():
                label = f"{title} ({name})"
                if self._scenarios.find_by_name(network.id, label) is None:
                    self._scenarios.add(
                        Scenario(
                            name=label,
                            network_id=network.id,
                            demand_type=demand,
                            duration_sec=DEMO_DURATION_SEC,
                            random_seed=DEFAULT_SEED,
                            coordination_enabled=True,
                            vehicle_mix=dict(DEFAULT_VEHICLE_MIX),
                        )
                    )
                    created += 1
        return created
