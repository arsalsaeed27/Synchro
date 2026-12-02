"""SUMO smoke test: build a 1-junction left-hand network, route 50 trips, run 120 steps over TraCI.

Proves the native SUMO install, the SUMO tools and the pinned ``traci`` package work together on this
machine. Excluded from CI (``-m "not sumo"``) because CI has no SUMO install.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
import traci

from synchro.config import Settings

pytestmark = [pytest.mark.sumo, pytest.mark.integration]

ARM_LENGTH_M = 200
STEPS = 120
TRIPS = 50

NODES_XML = f"""<nodes>
    <node id="C" x="0" y="0" type="traffic_light"/>
    <node id="N" x="0" y="{ARM_LENGTH_M}" type="priority"/>
    <node id="S" x="0" y="-{ARM_LENGTH_M}" type="priority"/>
    <node id="E" x="{ARM_LENGTH_M}" y="0" type="priority"/>
    <node id="W" x="-{ARM_LENGTH_M}" y="0" type="priority"/>
</nodes>
"""

EDGES_XML = "<edges>\n{}\n</edges>\n".format(
    "\n".join(
        f'    <edge id="{a}{b}" from="{a}" to="{b}" numLanes="2" speed="13.9"/>'
        for arm in ("N", "S", "E", "W")
        for a, b in ((arm, "C"), ("C", arm))
    )
)


def _run(cmd: list[str | Path], env: dict[str, str], cwd: Path) -> None:
    """Run a SUMO tool without a shell; fail the test with its output if it errors."""
    result = subprocess.run(
        [str(c) for c in cmd],
        env=env,
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"{cmd[0]} failed:\n{result.stdout}\n{result.stderr}"


def test_sumo_runs_one_junction(tmp_path: Path, settings: Settings) -> None:
    sumo_home = settings.require_sumo_home()
    env = {**os.environ, "SUMO_HOME": str(sumo_home)}

    nodes = tmp_path / "junction.nod.xml"
    edges = tmp_path / "junction.edg.xml"
    net = tmp_path / "junction.net.xml"
    trips = tmp_path / "junction.trips.xml"
    routes = tmp_path / "junction.rou.xml"
    nodes.write_text(NODES_XML, encoding="utf-8")
    edges.write_text(EDGES_XML, encoding="utf-8")

    _run(
        [
            settings.sumo_binary("netconvert"),
            "--node-files", nodes,
            "--edge-files", edges,
            "--lefthand", "true",
            "--output-file", net,
            "--no-warnings",
        ],
        env,
        tmp_path,
    )  # fmt: skip
    assert net.is_file()

    _run(
        [
            sys.executable,
            settings.sumo_tools_dir / "randomTrips.py",
            "--net-file", net,
            "--output-trip-file", trips,
            "--route-file", routes,
            "--seed", "1",
            "--begin", "0",
            "--end", str(TRIPS),
            "--period", "1",
            "--fringe-factor", "100",
            "--validate",
        ],
        env,
        tmp_path,
    )  # fmt: skip
    assert routes.is_file()

    traci.start(
        [
            str(settings.sumo_binary("sumo")),
            "--net-file", str(net),
            "--route-files", str(routes),
            "--step-length", "1.0",
            "--no-step-log", "true",
            "--no-warnings", "true",
        ]
    )  # fmt: skip
    try:
        assert traci.trafficlight.getIDList() == ("C",)
        departed = 0
        arrived = 0
        max_distance = 0.0
        for _ in range(STEPS):
            traci.simulationStep()
            departed += traci.simulation.getDepartedNumber()
            arrived += traci.simulation.getArrivedNumber()
            for veh in traci.vehicle.getIDList():
                max_distance = max(max_distance, traci.vehicle.getDistance(veh))
        time_now = traci.simulation.getTime()
    finally:
        traci.close()

    assert time_now == pytest.approx(STEPS)
    assert departed > 0, "no vehicle departed"
    assert max_distance > 50.0, f"vehicles barely moved (max distance {max_distance:.1f} m)"
    assert arrived > 0, "no vehicle crossed the junction and left the network"
