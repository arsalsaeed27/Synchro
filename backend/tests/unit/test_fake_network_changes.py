"""close_lane / set_edge_speed / add_vehicles on the fake simulator (the Protocol's contract)."""

from __future__ import annotations

import pytest

from synchro.ids import EdgeId, LaneId
from synchro.sim.traffic_simulator import TrafficSimulator
from tests.fakes.fake_simulator import OPEN_LANE, FakeSimulator

E = EdgeId("e1")


def test_close_lane_and_restore() -> None:
    sim: TrafficSimulator = FakeSimulator()
    lane = LaneId("e1_0")
    sim.close_lane(lane)
    assert "passenger" in sim.lane_state(lane).disallowed
    sim.set_lane_disallowed(lane, OPEN_LANE.disallowed)
    assert sim.lane_state(lane) == OPEN_LANE


def test_set_edge_speed_changes_every_lane_only_of_that_edge() -> None:
    sim = FakeSimulator(lanes_per_edge=3)
    sim.set_edge_speed(E, 5.0)
    assert [sim.lane_state(lane).max_speed for lane in sim.edge_lanes(E)] == [5.0] * 3
    assert sim.lane_state(LaneId("other_0")) == OPEN_LANE


def test_add_vehicles_needs_a_known_route() -> None:
    sim = FakeSimulator()
    with pytest.raises(ValueError, match="unknown route"):
        sim.add_vehicles("r", 1, "car")
    sim.add_route("r", sim.find_route(E, EdgeId("e2")))
    sim.add_vehicles("r", 2, "bus")
    assert sim.added == [(0.0, "r", "bus")] * 2
