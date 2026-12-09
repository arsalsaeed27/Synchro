"""Geometry and live vehicle positions share one coordinate system (real SUMO, real worker code)."""

from __future__ import annotations

import json
import math
import queue
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from synchro.config import get_settings
from synchro.domain.enums import RunSpeed
from synchro.domain.network_spec import load_network
from synchro.runtime.messages import Event, FrameProduced, RunFinished
from synchro.runtime.worker import execute_job
from synchro.sim.geometry import GEOMETRY_FILE, build_geometry, cached_geometry
from tests.real_runs import real_job

NETWORKS = ("demo_junction", "synchro_town", "murree_road")


@pytest.mark.parametrize("name", NETWORKS)
def test_committed_geometry_matches_the_committed_network(name: str, tmp_path: Path) -> None:
    spec = load_network(get_settings().networks_dir, name)
    polygons = spec.folder / f"{name}.poly.xml"
    built = cached_geometry(tmp_path, spec.net_file, spec, polygons)
    committed = json.loads((spec.folder / GEOMETRY_FILE).read_text(encoding="utf-8"))
    assert built == committed  # otherwise: python -m synchro.cli build-networks
    assert cached_geometry(tmp_path, spec.net_file) == built  # second call reads the cache


def test_a_bare_net_file_gives_geometry_without_names() -> None:
    spec = load_network(get_settings().networks_dir, "demo_junction")
    bare = build_geometry(spec.net_file)
    assert bare["lanes"] and bare["bus_stops"] == [] and bare["tls"][0]["heads"] == []


def _nearest_lane(x: float, y: float, lanes: Sequence[dict[str, Any]]) -> tuple[float, float]:
    """Distance to the closest lane segment and its heading (degrees clockwise from north)."""
    best = (math.inf, 0.0)
    for lane in lanes:
        for (ax, ay), (bx, by) in zip(lane["shape"], lane["shape"][1:], strict=False):
            dx, dy = bx - ax, by - ay
            length = dx * dx + dy * dy
            along = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / length)) if length else 0.0
            distance = math.hypot(x - ax - along * dx, y - ay - along * dy)
            if distance < best[0]:
                best = (distance, math.degrees(math.atan2(dx, dy)) % 360)
    return best


@pytest.mark.sumo
@pytest.mark.integration
def test_live_vehicle_positions_lie_on_the_geometry(tmp_path: Path) -> None:
    job = real_job(tmp_path, run_id=72, port=8950)
    scenario = replace(job.scenario, network="synchro_town", duration_sec=180)
    job = replace(job, scenario=scenario, speed=RunSpeed.MAX)
    events: list[Event] = []
    execute_job(job, queue.Queue(), events.append, alive=lambda: True)
    assert isinstance(events[-1], RunFinished), events[-1]

    spec = load_network(get_settings().networks_dir, "synchro_town")
    geometry = json.loads((spec.folder / GEOMETRY_FILE).read_text(encoding="utf-8"))
    min_x, min_y, max_x, max_y = geometry["bounds"]
    frames = [e.frame for e in events if isinstance(e, FrameProduced)]
    vehicles = [v for frame in frames for v in frame["vehicles"]]
    assert len(vehicles) > 100
    for _, x, y, *_rest in vehicles:
        assert min_x <= x <= max_x and min_y <= y <= max_y

    def parked(x: float, y: float) -> bool:
        """In the car park of an office or school: beside the lane, not on it."""
        near = any(math.hypot(p["x"] - x, p["y"] - y) < 25 for p in geometry["places"])
        return near and _nearest_lane(x, y, geometry["lanes"])[0] >= 1.7

    last = [v for v in frames[-1]["vehicles"] if not parked(v[1], v[2])]
    on_lane = []
    for _, x, y, angle, *_rest in last:
        distance, heading = _nearest_lane(x, y, geometry["lanes"])
        if distance < 1.7:  # the rest are turning inside a junction
            on_lane.append(abs((angle - heading + 180) % 360 - 180))
    assert len(on_lane) >= 0.8 * len(last)
    # driving along the lane, not against it: proves the axes, the angle convention and the
    # left-hand lane positions all agree
    assert sum(d < 45 for d in on_lane) >= 0.95 * len(on_lane)
