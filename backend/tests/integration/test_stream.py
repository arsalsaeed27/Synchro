"""WS /ws/runs/{id}: authentication, close codes, live messages and clean disconnects."""

from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from synchro.api.deps import AppContext
from synchro.api.main import create_app
from synchro.domain.enums import Role, RunStatus
from synchro.ids import RunId
from synchro.repositories.database import Database
from synchro.repositories.entity_repositories import RunRepository
from synchro.runtime.broadcaster import run_end_message, status_message
from tests.api_support import PASSWORDS, api_settings, seed
from tests.fakes.fake_launcher import FakeLauncher

pytestmark = [pytest.mark.db, pytest.mark.integration]


@dataclass
class Stream:
    client: TestClient
    context: AppContext
    run_id: RunId
    tokens: dict[Role, str]

    def url(self, role: Role = Role.VIEWER, run_id: int | None = None) -> str:
        return f"/ws/runs/{run_id or self.run_id}?token={self.tokens[role]}"

    def publish(self, message: dict[str, Any]) -> None:
        self.context.broadcaster.publish(self.run_id, message)

    def viewers(self) -> int:
        return self.context.broadcaster.viewer_count(self.run_id)


@pytest.fixture
def stream(database: Database, tmp_path: Path) -> Iterator[Stream]:
    settings = api_settings(tmp_path)
    app = create_app(settings, FakeLauncher())
    seed(database, settings)
    with TestClient(app) as client:
        tokens = {}
        for role, (username, password) in PASSWORDS.items():
            body = client.post(
                "/api/auth/login", json={"username": username, "password": password}
            ).json()
            tokens[role] = body["access_token"]
        started = client.post(
            "/api/runs",
            json={"scenario_id": 6, "mode": "ADAPTIVE"},
            headers={"Authorization": f"Bearer {tokens[Role.ADMIN]}"},
        )
        assert started.status_code == 202, started.text
        yield Stream(client, app.state.context, RunId(started.json()["run_id"]), tokens)


def close_code(stream: Stream, url: str) -> int:
    with stream.client.websocket_connect(url) as socket:
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
    return closed.value.code


@pytest.mark.parametrize("query", ["", "?token=nonsense"])
def test_a_bad_token_is_closed_with_4401(stream: Stream, query: str) -> None:
    assert close_code(stream, f"/ws/runs/{stream.run_id}{query}") == 4401
    assert stream.viewers() == 0


def test_an_unknown_run_is_closed_with_4404(stream: Stream) -> None:
    assert close_code(stream, stream.url(run_id=999)) == 4404


@pytest.mark.parametrize("role", list(Role))
def test_status_then_live_messages_until_run_end(stream: Stream, role: Role) -> None:
    with stream.client.websocket_connect(stream.url(role)) as socket:
        first = socket.receive_json()
        assert (first["type"], first["status"], first["run_id"]) == (
            "status",
            "QUEUED",
            stream.run_id,
        )
        stream.publish({"type": "snapshot", "t": 1.0, "vehicles": []})
        assert socket.receive_json()["t"] == 1.0
        stream.publish(run_end_message("FAILED", None, "boom"))
        assert socket.receive_json()["error"] == "boom"
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
    assert closed.value.code == 1000 and stream.viewers() == 0


def test_several_viewers_and_the_alias_path(stream: Stream) -> None:
    stream.publish(status_message(stream.run_id, "RUNNING", "3x", False, 40))
    stream.publish({"type": "snapshot", "t": 40.0})
    with stream.client.websocket_connect(stream.url()) as first:
        with stream.client.websocket_connect("/api" + stream.url(Role.ADMIN)) as second:
            for socket in (first, second):  # the cached status and snapshot greet a late viewer
                assert socket.receive_json()["speed"] == "3x"
                assert socket.receive_json()["t"] == 40.0
            assert stream.viewers() == 2
            stream.publish({"type": "decision", "t": 41})
            assert first.receive_json() == second.receive_json() == {"type": "decision", "t": 41}


def test_a_viewer_who_leaves_is_forgotten(stream: Stream) -> None:
    with stream.client.websocket_connect(stream.url()) as socket:
        socket.receive_json()
        assert stream.viewers() == 1
        socket.close()
        end = time.monotonic() + 5
        while stream.viewers() and time.monotonic() < end:
            time.sleep(0.02)
        assert stream.viewers() == 0


def test_a_finished_run_is_replayed_from_the_database(stream: Stream) -> None:
    with stream.context.database.session() as session:
        run = RunRepository(session).require(stream.run_id)
        run.status = RunStatus.FAILED
        run.error_message = "Stopped by user"
    with stream.client.websocket_connect(stream.url()) as socket:
        assert socket.receive_json()["status"] == "FAILED"
        assert socket.receive_json() == {
            "type": "run_end",
            "status": "FAILED",
            "summary": None,
            "error": "Stopped by user",
        }
