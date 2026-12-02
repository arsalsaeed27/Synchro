"""End-to-end check of a LIVE SYNCHRO API: sign in, create a scenario, run adaptive and fixed-timer,
watch both over the WebSocket, then print the results and the comparison.

    (in backend/, with the virtual environment active)
    python ../scripts/demo_flow.py          # API on http://localhost:8000

Credentials: SYNCHRO_USERNAME / SYNCHRO_PASSWORD, else SEED_ANALYST_* from the environment or
backend/.env. Nothing is hard-coded. Exit status 0 only if every step succeeded.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any

import httpx
from websockets.sync.client import connect

ENV_FILE = Path(__file__).resolve().parents[1] / "backend" / ".env"
FRAMES_BEFORE_SPEED_UP = 5
TIMEOUT_SEC = 300.0
SUMMARY_ROWS = (
    ("Average waiting time (s)", "avg_waiting_time_sec"),
    ("Average queue (veh)", "avg_queue_length"),
    ("Longest queue (veh)", "max_queue_length"),
    ("Average travel time (s)", "avg_travel_time_sec"),
    ("Throughput (veh/h)", "throughput_veh"),
    ("Vehicles completed", "vehicles_completed"),
)


class FlowError(Exception):
    """A step did not behave as documented."""


def setting(name: str) -> str | None:
    """An environment variable, else its line in backend/.env."""
    if name in os.environ:
        return os.environ[name]
    if ENV_FILE.is_file():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            key, found, value = line.partition("=")
            if found and key.strip() == name:
                return value.strip().strip('"')
    return None


def credentials() -> tuple[str, str]:
    username = setting("SYNCHRO_USERNAME") or setting("SEED_ANALYST_USERNAME")
    password = setting("SYNCHRO_PASSWORD") or setting("SEED_ANALYST_PASSWORD")
    if not username or not password:
        raise FlowError("No credentials: set SYNCHRO_USERNAME and SYNCHRO_PASSWORD")
    return username, password


def expect(response: httpx.Response, *codes: int) -> Any:
    if response.status_code not in codes:
        request = response.request
        raise FlowError(
            f"{request.method} {request.url.path}: {response.status_code} {response.text[:300]}"
        )
    return response.json()


def watch(client: httpx.Client, base: str, token: str, run_id: int) -> dict[str, Any]:
    """Stream one run to its end; returns what was seen."""
    url = f"{base.replace('http', 'ws', 1)}/ws/runs/{run_id}?token={token}"
    counts: dict[str, int] = {}
    reason = ""
    deadline = time.monotonic() + TIMEOUT_SEC
    with connect(url, max_size=None) as socket:
        while time.monotonic() < deadline:
            message = json.loads(socket.recv(timeout=60))
            kind = message["type"]
            counts[kind] = counts.get(kind, 0) + 1
            if kind == "snapshot" and counts[kind] == FRAMES_BEFORE_SPEED_UP:
                print(f"  t={message['t']:.0f} s, {len(message['vehicles'])} vehicles on the road")
                # 409 only if the run finished in the meantime
                expect(client.patch(f"/api/runs/{run_id}", json={"speed": "max"}), 200, 409)
            if kind == "decision" and not reason and message["action"] == "SWITCH":
                reason = f"{message['junction']} -> {message['to']}: {message['reason']}"
            if kind == "run_end":
                if message["status"] != "COMPLETED":
                    raise FlowError(f"run {run_id} ended {message['status']}: {message}")
                print(f"  received {counts}")
                if reason:
                    print(f"  first switch: {reason}")
                return counts
    raise FlowError(f"run {run_id} did not finish within {TIMEOUT_SEC:.0f} s")


def flow(base: str, network: str, duration: int, seed: int) -> None:
    with httpx.Client(base_url=base, timeout=60) as client:
        username, password = credentials()
        body = {"username": username, "password": password}
        token = expect(client.post("/api/auth/login", json=body), 200)["access_token"]
        client.headers["Authorization"] = f"Bearer {token}"
        me = expect(client.get("/api/auth/me"), 200)
        print(f"1. signed in as {me['username']} ({me['role']})")

        networks = expect(client.get("/api/networks"), 200)["items"]
        chosen = next((n for n in networks if n["name"] == network), None)
        if chosen is None:
            raise FlowError(f"network {network!r} is not seeded")
        geometry = expect(client.get(f"/api/networks/{chosen['id']}/geometry"), 200)
        print(f"2. {network}: {len(geometry['lanes'])} lanes, bounds {geometry['bounds']}")

        scenario = expect(
            client.post(
                "/api/scenarios",
                json={
                    "name": f"demo_flow {uuid.uuid4().hex[:8]}",
                    "network_id": chosen["id"],
                    "demand_type": "RUSH_HOUR",
                    "duration_sec": duration,
                    "random_seed": seed,
                },
            ),
            201,
        )
        print(f"3. scenario {scenario['id']}: RUSH_HOUR, {duration} s, seed {seed}")

        runs = {}
        for mode in ("ADAPTIVE", "FIXED_TIMER"):
            request = {"scenario_id": scenario["id"], "mode": mode, "speed": "6x"}
            runs[mode] = expect(client.post("/api/runs", json=request), 202)["run_id"]
        print(f"4. started runs {runs}")

        for mode, run_id in runs.items():
            print(f"5. streaming {mode} run {run_id}")
            counts = watch(client, base, token, run_id)
            if mode == "ADAPTIVE" and not counts.get("snapshot"):
                raise FlowError("no snapshot arrived on the live stream")

        for run_id in runs.values():
            run = expect(client.get(f"/api/runs/{run_id}"), 200)
            if run["status"] != "COMPLETED" or not run["summary"]:
                raise FlowError(f"run {run_id} has no results: {run['status']}")
        decisions = expect(client.get(f"/api/runs/{runs['ADAPTIVE']}/decisions"), 200)["total"]
        samples = expect(client.get(f"/api/runs/{runs['ADAPTIVE']}/metrics"), 200)["total"]
        print(f"6. stored for the adaptive run: {decisions} decisions, {samples} metric samples")

        comparison = expect(client.get(f"/api/results/{runs['ADAPTIVE']}/compare"), 200)
        report(comparison)
        export = client.get(f"/api/results/{comparison['comparison_id']}/export?format=csv")
        if export.status_code != 200 or not export.text.strip():
            raise FlowError(f"CSV export failed: {export.status_code}")
        print(f"8. CSV export: {len(export.text.splitlines())} lines")


def report(comparison: dict[str, Any]) -> None:
    fixed, adaptive = comparison["fixed"], comparison["adaptive"]
    print(f"7. comparison {comparison['comparison_id']}")
    print(f"   {'':26}{'fixed':>10}{'adaptive':>10}")
    for label, key in SUMMARY_ROWS:
        print(f"   {label:26}{fixed[key]:>10}{adaptive[key]:>10}")
    changes = ", ".join(
        f"{name} {value:+.1f}%" for name, value in comparison["change_pct"].items() if value
    )
    print(f"   change (adaptive vs fixed): {changes}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--network", default="synchro_town")
    parser.add_argument("--duration", type=int, default=300, help="simulated seconds")
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args()
    # Decision reasons contain arrows; a Windows console or pipe may use cp1252, which has none.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="replace")
    try:
        flow(args.base_url.rstrip("/"), args.network, args.duration, args.seed)
    except Exception as e:  # every failure must give a non-zero exit status
        print(f"FAILED: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    print("OK: every step succeeded")
    return 0


if __name__ == "__main__":
    sys.exit(main())
