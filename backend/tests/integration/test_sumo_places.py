"""Real SUMO: a car outside a school stands in the lane for a while, then drives on."""

from __future__ import annotations

import pytest

from synchro.config import Settings
from synchro.demand_profile import minutes
from synchro.domain.enums import DemandType
from synchro.domain.network_spec import load_network
from synchro.domain.value_objects import ScenarioSpec
from synchro.sim.demand_generator import DemandGenerator, kerbside_stops
from synchro.sim.session import SumoSession
from synchro.sim.sumo_traci_adapter import SumoTraciAdapter
from synchro.sim.traffic_simulator import SimulationConfig

pytestmark = pytest.mark.sumo


def test_stopped_cars_appear_before_the_school_window_and_leave() -> None:
    settings = Settings()
    network = load_network(settings.networks_dir, "synchro_town")
    scenario = ScenarioSpec(
        "k", "synchro_town", DemandType.ROUTINE, 600, 2026, start_min=minutes("06:55")
    )
    assert kerbside_stops(scenario, network)
    cfg = SimulationConfig(
        network=network,
        route_files=(DemandGenerator(settings).generate_routes(scenario),),
        seed=2026,
        end_time_sec=600,
    )
    schools = [(p.edge) for p in network.places if p.type == "school"]
    stood: dict[str, int] = {}
    left: set[str] = set()
    with SumoSession(SumoTraciAdapter(settings), cfg) as sim:
        for _ in range(420):  # 06:55 to 07:02
            sim.step()
            conn = sim._conn  # type: ignore[attr-defined]
            for edge in schools:
                for vid in conn.edge.getLastStepVehicleIDs(edge):
                    if conn.vehicle.isStopped(vid):
                        stood[vid] = stood.get(vid, 0) + 1
            left |= {v for v in stood if v not in conn.vehicle.getIDList()}
    assert stood and left
    assert all(seconds <= 62 for seconds in stood.values())
