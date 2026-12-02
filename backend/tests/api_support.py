"""Shared set-up for API tests: settings for the test database, seeded data, signed-in clients."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import httpx
from fastapi import FastAPI
from pydantic import SecretStr

from synchro.api.main import create_app
from synchro.config import Settings
from synchro.domain.entities import RunSummary, SimulationRun
from synchro.domain.enums import Role, RunStatus
from synchro.repositories.database import Database
from synchro.runtime.messages import RunLauncher
from synchro.services.seed_service import SeedService
from tests.db import database_url

PASSWORDS = {
    Role.ADMIN: ("boss", "boss-password"),
    Role.ANALYST: ("ana", "ana-password"),
    Role.VIEWER: ("vic", "vic-password"),
}
SECRET = "test-secret-" + "x" * 40


def api_settings(tmp_path: Path, **overrides: object) -> Settings:
    """Settings of the developer's machine, redirected to the test database and a temp folder."""
    update: dict[str, object] = {
        "database_url": database_url(),
        "jwt_secret": SecretStr(SECRET),
        "runs_dir": tmp_path / "runs",
        "imports_dir": tmp_path / "imported",
        "login_max_failures": 5,
        "bcrypt_rounds": 4,
        "seed_admin_username": PASSWORDS[Role.ADMIN][0],
        "seed_admin_password": SecretStr(PASSWORDS[Role.ADMIN][1]),
        "seed_analyst_username": PASSWORDS[Role.ANALYST][0],
        "seed_analyst_password": SecretStr(PASSWORDS[Role.ANALYST][1]),
        "seed_viewer_username": PASSWORDS[Role.VIEWER][0],
        "seed_viewer_password": SecretStr(PASSWORDS[Role.VIEWER][1]),
    }
    update.update(overrides)
    return Settings().model_copy(update=update)


def seed(database: Database, settings: Settings) -> None:
    with database.session() as session:
        SeedService(session, settings).run()


class Api:
    """An in-process API with one HTTP client; ``headers[role]`` signs a request."""

    def __init__(self, app: FastAPI, client: httpx.AsyncClient, database: Database) -> None:
        self.app = app
        self.client = client
        self.database = database
        self.headers: dict[Role, dict[str, str]] = {}

    async def sign_in(self) -> None:
        for role, (username, password) in PASSWORDS.items():
            response = await self.client.post(
                "/api/auth/login", json={"username": username, "password": password}
            )
            assert response.status_code == 200, response.text
            self.headers[role] = {"Authorization": f"Bearer {response.json()['access_token']}"}

    @property
    def admin(self) -> dict[str, str]:
        return self.headers[Role.ADMIN]

    @property
    def analyst(self) -> dict[str, str]:
        return self.headers[Role.ANALYST]

    @property
    def viewer(self) -> dict[str, str]:
        return self.headers[Role.VIEWER]

    def complete_run(self, run_id: int, avg_wait: float = 20.0) -> None:
        """Mark a run COMPLETED with a summary, as the worker's final event would."""
        with self.database.session() as session:
            run = session.get(SimulationRun, run_id)
            assert run is not None
            run.status = RunStatus.COMPLETED
            run.ended_at = datetime.now(UTC)
            run.summary = RunSummary(
                avg_waiting_time_sec=avg_wait,
                avg_queue_length=avg_wait / 4,
                max_queue_length=int(avg_wait),
                avg_travel_time_sec=avg_wait + 60,
                throughput_veh=1000,
                vehicles_completed=250,
                duration_sec=900,
            )

    def set_status(self, run_id: int, status: RunStatus, sim_time: int = 0) -> None:
        with self.database.session() as session:
            run = session.get(SimulationRun, run_id)
            assert run is not None
            run.status = status
            run.sim_time_sec = sim_time


@asynccontextmanager
async def running_api(
    settings: Settings, launcher: RunLauncher, database: Database
) -> AsyncIterator[Api]:
    """Start the app (with its lifespan) and sign in once per role."""
    app = create_app(settings, launcher)
    seed(database, settings)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            api = Api(app, client, database)
            await api.sign_in()
            yield api
