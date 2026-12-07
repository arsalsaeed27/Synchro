"""The whole system: HTTP and WebSocket against a live server, real worker processes, real SUMO."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Iterator
from functools import partial
from pathlib import Path
from typing import Any

import httpx
import pytest
from websockets.sync.client import ClientConnection, connect

from synchro.domain.enums import Role
from synchro.repositories.database import Database
from tests.api_support import PASSWORDS, api_settings
from tests.live_server import live_server
from tests.processes import sumo_pids, until

pytestmark = [pytest.mark.sumo, pytest.mark.db, pytest.mark.integration]

DEMO_FLOW = Path(__file__).resolve().parents[3] / "scripts" / "demo_flow.py"
TOWN = 2


@pytest.fixture
def server(database: Database, tmp_path: Path) -> Iterator[str]:
    before = sumo_pids()
    with live_server(api_settings(tmp_path, traci_base_port=8960), database) as url:
        yield url
    until(lambda: not sumo_pids() - before, what="every SUMO process to exit")


def sign_in(url: str) -> tuple[httpx.Client, str]:
    username, password = PASSWORDS[Role.ANALYST]
    client = httpx.Client(base_url=url, timeout=60)
    body = client.post("/api/auth/login", json={"username": username, "password": password}).json()
    client.headers["Authorization"] = f"Bearer {body['access_token']}"
    return client, body["access_token"]


def next_of(socket: ClientConnection, kind: str, limit: int = 3000, **match: Any) -> Any:
    for _ in range(limit):
        message = json.loads(socket.recv(timeout=60))
        if message["type"] == kind and all(message.get(k) == v for k, v in match.items()):
            return message
    raise AssertionError(f"no {kind} {match} in {limit} messages")


def test_stream_inject_stop_and_compare(server: str) -> None:
    client, token = sign_in(server)
    ws = server.replace("http", "ws")
    scenario = client.post(
        "/api/scenarios",
        json={
            "name": "live",
            "network_id": TOWN,
            "demand_type": "RUSH_HOUR",
            "duration_sec": 600,
            "random_seed": 7,
        },
    ).json()
    started = client.post(
        "/api/runs", json={"scenario_id": scenario["id"], "mode": "ADAPTIVE", "speed": "6x"}
    )
    assert started.status_code == 202, started.text
    run_id = started.json()["run_id"]

    with connect(f"{ws}/ws/runs/{run_id}?token={token}", max_size=None) as socket:
        assert next_of(socket, "status")["run_id"] == run_id
        frame = next_of(socket, "snapshot")
        assert frame["signals"].keys() == {"J1", "J2", "J3", "J4"}
        until(lambda: client.get(f"/api/runs/{run_id}").json()["status"] == "RUNNING")
        next_of(socket, "decision")  # past the first minimum green
        incident = client.post(
            f"/api/runs/{run_id}/incidents",
            json={"type": "LANE_CLOSURE", "target_edge_id": "eb_j2_u", "duration_sec": 120},
        )
        assert incident.status_code == 201, incident.text
        applied = next_of(socket, "incident", state="applied")
        assert applied["id"] == incident.json()["id"] and applied["edge"] == "eb_j2_u"
        assert client.delete(f"/api/runs/{run_id}").status_code == 202
        end = next_of(socket, "run_end")
    assert (end["status"], end["error"]) == ("FAILED", "Stopped by user")

    # run_end is sent only after everything has been saved
    run = client.get(f"/api/runs/{run_id}").json()
    assert (run["status"], run["error_message"], run["summary"]) == (
        "FAILED",
        "Stopped by user",
        None,
    )
    (stored,) = client.get(f"/api/runs/{run_id}/incidents").json()
    assert stored["applied_at"] is not None
    assert client.get(f"/api/runs/{run_id}/decisions").json()["total"] > 0
    assert client.get(f"/api/results/{run_id}/compare").status_code == 409

    ids = []
    for mode in ("ADAPTIVE", "FIXED_TIMER"):
        body = {"scenario_id": scenario["id"], "mode": mode, "speed": "max"}
        ids.append(client.post("/api/runs", json=body).json()["run_id"])

    def over(run: int) -> bool:
        return client.get(f"/api/runs/{run}").json()["status"] in ("COMPLETED", "FAILED")

    for finished in ids:
        until(partial(over, finished), 120, f"run {finished}")
    comparison = client.get(f"/api/results/{ids[0]}/compare")
    assert comparison.status_code == 200, comparison.text
    body = comparison.json()
    assert body["adaptive"]["vehicles_completed"] > 0 and body["fixed"]["vehicles_completed"] > 0
    assert body["change_pct"]["waiting_time"] is not None
    client.close()


def test_demo_flow_passes_against_a_live_server(server: str) -> None:
    username, password = PASSWORDS[Role.ANALYST]
    result = subprocess.run(
        [sys.executable, str(DEMO_FLOW), "--base-url", server, "--duration", "180"],
        env={**os.environ, "SYNCHRO_USERNAME": username, "SYNCHRO_PASSWORD": password}
        # a Windows pipe: the arrows in decision reasons must not crash the script
        | {"PYTHONIOENCODING": "cp1252"},
        capture_output=True,
        encoding="cp1252",  # read what we told the child to write, on every platform
        errors="replace",
        timeout=400,
        check=False,
    )
    print(result.stdout)
    assert result.returncode == 0, result.stderr


def test_demo_flow_fails_loudly(server: str) -> None:
    result = subprocess.run(
        [sys.executable, str(DEMO_FLOW), "--base-url", server],
        env={**os.environ, "SYNCHRO_USERNAME": "nobody", "SYNCHRO_PASSWORD": "wrong password"},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 1 and "FAILED" in result.stderr
