"""Real SUMO: road works leave a lane open; place visitors park, drive on and are all counted."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from synchro.config import Settings
from synchro.control.controller_factory import ControllerFactory
from synchro.demand_profile import minutes
from synchro.domain.enums import ControlMode, DemandType
from synchro.domain.incidents import RoadWorks
from synchro.domain.network_spec import load_network
from synchro.domain.value_objects import ScenarioSpec
from synchro.ids import EdgeId, IncidentId, RunId
from synchro.runtime.events import RunEventListener, StepSnapshot
from synchro.runtime.simulation_runner import RunRequest, SimulationRunner
from synchro.sim.demand_generator import DemandGenerator
from synchro.sim.sumo_traci_adapter import SumoTraciAdapter

pytestmark = pytest.mark.sumo


class Watch(RunEventListener):
    """Follows every vehicle: where it was last seen and whether it parked."""

    def __init__(self, sim: SumoTraciAdapter) -> None:
        self.sim = sim
        self.last: dict[str, str] = {}
        self.parked: set[str] = set()
        self.passed_works: set[str] = set()

    def on_step(self, snapshot: StepSnapshot) -> None:
        conn = self.sim._conn
        for vid in conn.vehicle.getIDList():
            road = str(conn.vehicle.getRoadID(vid))
            if road:
                self.last[vid] = road
            if conn.vehicle.isStoppedParking(vid):
                self.parked.add(vid)
            if road == "wb_e_j3" and conn.vehicle.getLaneIndex(vid) == 1:
                if conn.vehicle.getSpeed(vid) > 1:
                    self.passed_works.add(vid)

    def on_run_end(self, summary: object) -> None:
        pass


def test_visitors_park_and_everyone_leaves_through_an_exit(tmp_path: object) -> None:
    settings = Settings()
    network = load_network(settings.networks_dir, "synchro_town")
    scenario = ScenarioSpec(
        "v", "synchro_town", DemandType.ROUTINE, 600, 2026, start_min=minutes("07:10")
    )
    routes = DemandGenerator(settings).generate_routes(scenario)
    visitors, others = set(), set()
    for vehicle in ET.parse(routes).getroot().iter("vehicle"):
        spots = [s.get("parkingArea") for s in vehicle.iter("stop")]
        (visitors if any(spots) else others).add(vehicle.attrib["id"])
    sim = SumoTraciAdapter(settings)
    watch = Watch(sim)
    works = RoadWorks(incident_id=IncidentId(1), target_edge_id=EdgeId("wb_e_j3"), lane_index=0)
    runner = SimulationRunner(
        RunRequest(RunId(1), scenario, ControlMode.ADAPTIVE, incidents=(works,)),
        network,
        [routes],
        sim,
        ControllerFactory.from_settings(settings),
        settings.timing,
        listeners=[watch],
    )
    summary = runner.execute()

    gone_in_time = {v for v in visitors if v in watch.last}
    assert len(watch.parked & gone_in_time) > 0.6 * len(gone_in_time)
    assert not watch.parked & others  # nobody else turns in

    # every vehicle that entered is accounted for: left through an exit, or still on the map
    assert summary.vehicles_entered == summary.vehicles_completed + summary.vehicles_on_map
    exits = {str(s.edge) for s in network.sinks}
    finished = [v for v in watch.parked if watch.last[v] in exits]
    assert finished  # visitors went on to leave the map

    assert len(watch.passed_works) > 20  # the open lane keeps moving past the works
