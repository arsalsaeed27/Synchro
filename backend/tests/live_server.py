"""A real uvicorn server on a free port, with the real SimulationManager (spawned workers)."""

from __future__ import annotations

import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager

import uvicorn

from synchro.api.main import create_app
from synchro.config import Settings
from synchro.repositories.database import Database
from synchro.runtime.simulation_manager import SimulationManager
from tests.api_support import seed
from tests.processes import until


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@contextmanager
def live_server(settings: Settings, database: Database) -> Iterator[str]:
    """Serve on a thread; yields the base URL. Stopping it stops every run."""
    SimulationManager.reset_instance()
    seed(database, settings)
    port = _free_port()
    config = uvicorn.Config(create_app(settings), host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        until(lambda: server.started or not thread.is_alive(), 20, "the server to start")
        assert server.started
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(60)
        SimulationManager.reset_instance()
