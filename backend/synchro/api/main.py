"""The FastAPI application: ``uvicorn synchro.api.main:app``.

This process never imports ``traci``: simulations run in worker processes.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from functools import partial
from typing import Final

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from synchro.api.deps import AppContext
from synchro.api.error_handlers import register_error_handlers
from synchro.api.routers import auth, incidents, networks, results, runs, scenarios, stream, users
from synchro.config import Settings, get_settings
from synchro.domain.enums import RunStatus
from synchro.domain.network_spec import load_network
from synchro.errors import DomainValidationError
from synchro.logging_context import LOG_FORMAT, RunIdFilter
from synchro.repositories.database import Database
from synchro.repositories.entity_repositories import NetworkRepository, RunRepository
from synchro.runtime.broadcaster import BroadcastFeed, LiveStreamBroadcaster
from synchro.runtime.messages import RunJob, RunLauncher
from synchro.runtime.persistence_listener import RunPersister
from synchro.runtime.process_events import ProcessRunListener
from synchro.runtime.simulation_manager import SimulationManager
from synchro.security.log_redaction import install_redaction
from synchro.security.passwords import PasswordHasher
from synchro.security.throttle import LoginThrottle
from synchro.security.tokens import TokenService

API_PREFIX: Final = "/api"
MIN_SECRET_CHARS: Final = 32


def _configure_logging() -> None:
    root = logging.getLogger("synchro")
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.addFilter(RunIdFilter())
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        root.addHandler(handler)
        root.setLevel(logging.INFO)
    install_redaction()


def check_secret(settings: Settings) -> None:
    """Refuse to serve with a guessable signing key."""
    secret = settings.jwt_secret.get_secret_value()
    if secret == "change-me" or len(secret) < MIN_SECRET_CHARS:
        raise DomainValidationError(
            f"Set JWT_SECRET in backend/.env to at least {MIN_SECRET_CHARS} random characters: "
            'python -c "import secrets; print(secrets.token_urlsafe(48))"'
        )


def run_listeners(
    database: Database, broadcaster: LiveStreamBroadcaster, job: RunJob
) -> Sequence[ProcessRunListener]:
    """The observers of one run. The order matters: results are saved before viewers are told."""
    with database.session() as session:
        networks = NetworkRepository(session)
        network = networks.find_by_name(job.scenario.network)
        assert network is not None  # the run was created from this network's scenario
        junction_ids = networks.junction_ids(network.id)
    spec = load_network(job.networks_dir, job.scenario.network)
    # SC: upcasting — two unrelated jobs, one base type; the manager only knows the base.
    return [
        RunPersister(database, job.run_id, junction_ids),
        BroadcastFeed(broadcaster, job.run_id, spec, job.speed.value, job.incidents),
    ]


def fail_interrupted_runs(database: Database) -> None:
    """Runs left QUEUED or RUNNING by an earlier API process have no worker any more."""
    with database.session() as session:
        for run in RunRepository(session).active():
            run.status = RunStatus.FAILED
            run.paused = False
            run.error_message = "Interrupted: the API was restarted"
            run.ended_at = datetime.now(UTC)


def create_app(settings: Settings | None = None, launcher: RunLauncher | None = None) -> FastAPI:
    """Build the application. Tests pass their own settings and, optionally, a launcher; without
    one the SimulationManager singleton runs the simulations."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        _configure_logging()
        check_secret(settings)
        database = Database(settings.database_url)
        broadcaster = LiveStreamBroadcaster(settings.stream_queue_size)
        manager: SimulationManager | None = None
        if launcher is None:
            manager = SimulationManager.get_instance()
            manager.configure(
                settings.max_concurrent_runs, partial(run_listeners, database, broadcaster)
            )
            fail_interrupted_runs(database)
        run_launcher = manager or launcher
        assert run_launcher is not None
        app.state.context = AppContext(
            settings=settings,
            database=database,
            launcher=run_launcher,
            broadcaster=broadcaster,
            hasher=PasswordHasher(settings.bcrypt_rounds),
            tokens=TokenService(
                settings.jwt_secret.get_secret_value(),
                algorithm=settings.jwt_algorithm,
                expire_minutes=settings.jwt_expire_minutes,
            ),
            throttle=LoginThrottle(settings.login_max_failures, settings.login_window_sec),
        )
        try:
            yield
        finally:
            if manager is not None:
                manager.shutdown()  # children stop, SUMO closes, results are written
            database.dispose()

    app = FastAPI(
        title="SYNCHRO API",
        version="1.0.0",
        description="Adaptive versus fixed-timer signal control on SUMO networks.",
        lifespan=lifespan,
        separate_input_output_schemas=False,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["Content-Disposition"],
    )
    register_error_handlers(app)
    for module in (auth, users, networks, scenarios, runs, incidents, results):
        app.include_router(module.router, prefix=API_PREFIX)
    app.include_router(stream.router)  # /ws/runs/{id}, as in FRONTEND.md
    app.include_router(stream.router, prefix=API_PREFIX)  # alias under /api
    return app


app = create_app()
