"""Lane closure, edge speed and vehicle insertion against a real SUMO."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from synchro.config import Settings
from synchro.domain.network_spec import load_network
from synchro.ids import EdgeId, LaneId
from synchro.sim.sumo_traci_adapter import SumoTraciAdapter
from synchro.sim.traffic_simulator import SimulationConfig

pytestmark = [pytest.mark.sumo, pytest.mark.integration]

ENTRY = EdgeId("eb_w_p1")  # western fringe, 2 lanes
EXIT = EdgeId("eb_j3_e")


@pytest.fixture
def sim(settings: Settings, tmp_path: Path) -> Iterator[SumoTraciAdapter]:
    """synchro_town with no background traffic, one named route across the corridor."""
    empty = tmp_path / "empty.rou.xml"
    empty.write_text("<routes/>\n", encoding="utf-8")
    adapter = SumoTraciAdapter(settings)
    adapter.start(
        SimulationConfig(
            load_network(settings.networks_dir, "synchro_town"),
            (empty,),
            seed=1,
            end_time_sec=600,
            log_dir=tmp_path,
        )
    )
    try:
        adapter.add_route("through", adapter.find_route(ENTRY, EXIT))
        yield adapter
    finally:
        adapter.close()


def run(adapter: SumoTraciAdapter, steps: int) -> None:
    for _ in range(steps):
        adapter.step()


def test_add_vehicles_inserts_them(sim: SumoTraciAdapter) -> None:
    sim.add_vehicles("through", 3, "car")
    run(sim, 10)
    assert len(sim.vehicle_frames()) == 3


def test_add_vehicles_twice_in_the_same_step(sim: SumoTraciAdapter) -> None:
    sim.add_vehicles("through", 1, "car")
    sim.add_vehicles("through", 1, "motorcycle")
    run(sim, 10)
    assert sorted(f.vtype for f in sim.vehicle_frames()) == ["car", "motorcycle"]


def test_close_lane_keeps_vehicles_off_it(sim: SumoTraciAdapter) -> None:
    kerb = LaneId(f"{ENTRY}_0")
    before = sim.lane_state(kerb)
    sim.close_lane(kerb)
    assert "passenger" in sim.lane_state(kerb).disallowed
    used: set[float] = set()
    for _ in range(6):
        sim.add_vehicles("through", 1, "car")
        run(sim, 2)
        used.add(float(sim._conn.lane.getLastStepVehicleNumber(kerb)))
    assert used == {0.0}
    assert sim.vehicle_frames(), "vehicles should be using the other lane"
    sim.set_lane_disallowed(kerb, before.disallowed)
    assert sim.lane_state(kerb) == before


def test_closing_every_lane_does_not_kill_the_run(sim: SumoTraciAdapter) -> None:
    """BUG-007: vehicles whose route uses a fully closed edge must wait, not abort SUMO."""
    blocked = EdgeId("eb_p3_j3")
    lanes = sim.edge_lanes(blocked)
    before = [sim.lane_state(lane) for lane in lanes]
    for lane in lanes:
        sim.close_lane(lane)
    sim.add_vehicles("through", 2, "car")  # inserted AFTER the closure: the fatal case
    run(sim, 60)
    assert len(sim.vehicle_frames()) == 2  # still there, queued
    for lane, state in zip(lanes, before, strict=True):
        sim.set_lane_disallowed(lane, state.disallowed)
    run(sim, 120)
    assert sim.vehicle_frames() == ()  # they continued once it reopened


def test_reroute_around_uses_an_alternative(sim: SumoTraciAdapter) -> None:
    # the service road runs alongside eb_sa_sb: a vehicle planned via svc can use the main road
    service = EdgeId("svc")
    via_service = (
        EdgeId("eb_w_p1"),
        EdgeId("eb_p1_j1"),
        EdgeId("eb_j1_sa"),
        service,
        EdgeId("eb_sb_p2"),
        EdgeId("eb_p2_j2"),
        EdgeId("eb_j2_u"),
    )
    sim.add_route("service", via_service)
    sim.add_vehicles("service", 1, "car")
    run(sim, 3)
    sim.close_lane(LaneId("svc_0"))
    assert sim.reroute_around(service) == 1
    assert sim.reroute_around(service) == 0  # each vehicle is only tried once
    road = str(sim._conn.vehicle.getIDList()[0])
    assert "svc" not in sim._conn.vehicle.getRoute(road)


def test_set_edge_speed_slows_traffic_and_restores(sim: SumoTraciAdapter) -> None:
    lanes = sim.edge_lanes(ENTRY)
    assert len(lanes) == 2
    before = {lane: sim.lane_state(lane) for lane in lanes}
    sim.set_edge_speed(ENTRY, 3.0)
    assert all(sim.lane_state(lane).max_speed == 3.0 for lane in lanes)
    sim.add_vehicles("through", 2, "car")
    run(sim, 15)
    assert sim.vehicle_frames()
    assert all(f.speed <= 3.5 for f in sim.vehicle_frames())
    for lane, state in before.items():
        sim.set_lane_speed(lane, state.max_speed)
    assert {lane: sim.lane_state(lane) for lane in lanes} == before
