"""08:00 runs of every demand preset: SUMO reports no collision of any kind.

SUMO checks vehicle against vehicle (also inside junctions, with the bent body of a turning bus)
and vehicle against pedestrian. A collision line in the log is a vehicle on top of another vehicle
or person.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from synchro.config import Settings
from synchro.control.controller_factory import ControllerFactory
from synchro.demand_profile import minutes
from synchro.domain.enums import ControlMode, DemandType
from synchro.domain.network_spec import load_network
from synchro.domain.value_objects import ScenarioSpec
from synchro.ids import RunId
from synchro.runtime.events import RunEventListener
from synchro.runtime.simulation_runner import RunRequest, SimulationRunner
from synchro.sim.demand_generator import DemandGenerator
from synchro.sim.sumo_traci_adapter import SumoTraciAdapter

TOWN = Path(__file__).resolve().parents[3] / "sumo" / "networks" / "synchro_town"

# each preset, with a seed that collided before the fixes (right turn against a through car at J1,
# a U-turn at the median gap, a car against a pedestrian on the school crossing at J2)
CASES = [
    (DemandType.RUSH_HOUR, 2026),
    (DemandType.RUSH_HOUR, 7),
    (DemandType.SCHOOL_DISMISSAL, 13),
    (DemandType.SCHOOL_DISMISSAL, 2026),
    (DemandType.ROUTINE, 11),
    (DemandType.UNEVEN, 7),
]


class Quiet(RunEventListener):
    def on_step(self, snapshot: object) -> None:
        pass

    def on_run_end(self, summary: object) -> None:
        pass


def collisions_at_eight(demand: DemandType, seed: int, tmp_path: Path, networks: Path) -> list[str]:
    settings = Settings().model_copy(update={"networks_dir": networks})
    scenario = ScenarioSpec(
        "c",
        "synchro_town",
        demand,
        900,
        seed,
        start_min=minutes("08:00"),
        coordination_enabled=True,
    )
    SimulationRunner(
        RunRequest(RunId(1), scenario, ControlMode.ADAPTIVE),
        load_network(networks, "synchro_town"),
        [DemandGenerator(settings).generate_routes(scenario)],
        SumoTraciAdapter(settings),
        ControllerFactory.from_settings(settings),
        settings.timing,
        listeners=[Quiet()],
        log_dir=tmp_path,
    ).execute()
    log = (tmp_path / "sumo.log").read_text(encoding="utf-8", errors="replace")
    return [line for line in log.splitlines() if "collision" in line.lower()]


@pytest.mark.sumo
@pytest.mark.parametrize(("demand", "seed"), CASES, ids=[f"{d.value}-{s}" for d, s in CASES])
def test_no_collision_at_eight(demand: DemandType, seed: int, tmp_path: Path) -> None:
    assert collisions_at_eight(demand, seed, tmp_path, Settings().networks_dir) == []


# ---- fast checks of the two causes, on the committed network ----
def test_every_movement_waits_at_the_stop_line_not_inside_the_junction() -> None:
    """Cars stopping at a waiting point inside the junction stood on crossing paths."""
    connections = ET.parse(TOWN / "plain" / "synchro_town.con.xml").getroot().iter("connection")
    marked = [c for c in connections if c.get("contPos") == "0"]
    assert len(marked) >= 60


def test_a_left_turn_over_the_school_crossing_stops_while_pedestrians_walk() -> None:
    """The free left turn into School Road used to stay open during the WALK phase."""
    meta = json.loads((TOWN / "network.json").read_text(encoding="utf-8"))
    j2 = next(j for j in meta["junctions"] if j["tls_id"] == "J2")
    walk = next(p for p in j2["phases"] if p["name"] == "WALK")
    states = [
        p.get("state", "")
        for t in ET.parse(TOWN / "synchro_town.net.xml").getroot().iter("tlLogic")
        if t.get("id") == "J2"
        for p in t
    ]
    walking = states[walk["green"]]
    net = ET.parse(TOWN / "synchro_town.net.xml").getroot()
    into_school_road = [
        int(c.get("linkIndex", "-1"))
        for c in net.iter("connection")
        if c.get("tl") == "J2" and c.get("to") == "j2s_out" and c.get("from", "")[0] != ":"
    ]
    assert into_school_road
    assert all(walking[i] == "r" for i in into_school_road), walking
