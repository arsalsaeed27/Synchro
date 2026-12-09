"""Real SUMO: rain lowers speed; a breakdown is removed without counting as a trip."""

from __future__ import annotations

import pytest

from synchro.config import Settings
from synchro.control.incident_effects import INCIDENT_VEHICLE_TYPES
from synchro.domain.enums import DemandType
from synchro.domain.network_spec import load_network
from synchro.domain.value_objects import DEFAULT_VEHICLE_MIX, ScenarioSpec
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


def test_a_vehicle_for_a_closed_road_is_skipped_not_fatal() -> None:
    settings = Settings()
    network = load_network(settings.networks_dir, "synchro_town")
    cfg = SimulationConfig(network=network, route_files=(), seed=1, end_time_sec=100)
    with SumoSession(SumoTraciAdapter(settings), cfg) as sim:
        sim.step()
        sim.add_route("r", (EdgeId("eb_j3_e"),))
        for lane in sim.edge_lanes(EdgeId("eb_j3_e")):
            sim.close_lane(lane)
        assert sim.add_vehicles("r", 1, "car") == ()
        sim.step()


def test_local_rain_slows_vehicles_inside_its_area_only() -> None:
    settings = Settings()
    network = load_network(settings.networks_dir, "synchro_town")
    cfg = SimulationConfig(network=network, route_files=(), seed=1, end_time_sec=200)
    with SumoSession(SumoTraciAdapter(settings), cfg) as sim:
        sim.step()
        # two long open roads far apart: one under the rain, one dry
        sim.add_route("wet", (EdgeId("eb_j3_e"),))
        sim.add_route("dry", (EdgeId("wb_j1_w"),))
        sim.set_slow_zone("rain", EdgeId("eb_j3_e"), 100.0, 0.7)
        (wet,) = sim.add_vehicles("wet", 1, "car")
        (dry,) = sim.add_vehicles("dry", 1, "car")

        def speeds() -> dict[str, float]:
            return {v.vehicle_id: v.speed for v in sim.vehicle_frames()}

        for _ in range(12):  # mid-road: inside the circle around the middle
            sim.step()
        during = speeds()
        assert during[wet] < 0.8 * during[dry]
        sim.clear_slow_zone("rain")
        for _ in range(3):
            sim.step()
        after = speeds()
        assert after[wet] > 0.9 * after[dry]


def test_every_incident_vehicle_type_is_loaded_for_synchro_town() -> None:
    settings = Settings()
    network = load_network(settings.networks_dir, "synchro_town")
    cfg = SimulationConfig(network=network, route_files=(), seed=1, end_time_sec=10)
    with SumoSession(SumoTraciAdapter(settings), cfg) as sim:
        assert set(INCIDENT_VEHICLE_TYPES) <= sim.vehicle_types()
        assert set(DEFAULT_VEHICLE_MIX) <= sim.vehicle_types()
