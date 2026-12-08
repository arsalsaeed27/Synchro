"""Real SUMO: rain lowers speed; a breakdown is removed without counting as a trip."""

from __future__ import annotations

import pytest

from synchro.config import Settings
from synchro.domain.enums import DemandType
from synchro.domain.network_spec import load_network
from synchro.domain.value_objects import ScenarioSpec
from synchro.ids import EdgeId, LaneId
from synchro.sim.demand_generator import DemandGenerator
from synchro.sim.session import SumoSession
from synchro.sim.sumo_traci_adapter import SumoTraciAdapter
from synchro.sim.traffic_simulator import SimulationConfig

pytestmark = pytest.mark.sumo


def mean_speed(rain: bool) -> float:
    settings = Settings()
    scenario = ScenarioSpec("r", "synchro_town", DemandType.ROUTINE, 300, 2026)
    cfg = SimulationConfig(
        network=load_network(settings.networks_dir, "synchro_town"),
        route_files=(DemandGenerator(settings).generate_routes(scenario),),
        seed=2026,
        end_time_sec=300,
    )
    speeds: list[float] = []
    with SumoSession(SumoTraciAdapter(settings), cfg) as sim:
        sim.set_rain(rain)
        for _ in range(240):
            sim.step()
            speeds += [v.speed for v in sim.vehicle_frames() if v.speed > 1]
    return sum(speeds) / len(speeds)


def test_rain_lowers_speed() -> None:
    assert mean_speed(True) < 0.85 * mean_speed(False)


def test_a_broken_down_vehicle_stands_then_disappears() -> None:
    settings = Settings()
    network = load_network(settings.networks_dir, "synchro_town")
    cfg = SimulationConfig(network=network, route_files=(), seed=1, end_time_sec=100)
    with SumoSession(SumoTraciAdapter(settings), cfg) as sim:
        sim.step()
        sim.add_route("r", (EdgeId("eb_j3_e"),))
        length = sim.lane_length(LaneId("eb_j3_e_0"))
        vehicle = sim.add_stopped_vehicle("r", "breakdown", 0, length / 2 - 0.0042)
        for _ in range(30):
            sim.step()
        (frame,) = sim.vehicle_frames()
        assert frame.speed == 0
        sim.remove_vehicle(vehicle)
        assert sim.step().completed == ()
        assert sim.vehicle_frames() == ()
