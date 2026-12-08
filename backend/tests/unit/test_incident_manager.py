"""Incidents: dispatch by type, exact restore, rollback on failure, capacity factors, surge."""

from __future__ import annotations

import queue
from collections.abc import Collection, Sequence
from dataclasses import dataclass

import pytest

from synchro.control.adaptive_controller import AdaptiveController
from synchro.control.incident_effects import IncidentContext, apply_incident
from synchro.control.incident_manager import IncidentManager, IncidentMessage
from synchro.control.network_changes import NetworkChanges
from synchro.control.safety_guard import SafetyGuard
from synchro.domain.incidents import (
    ClearIncident,
    DemandSurge,
    EmergencyVehicle,
    IncidentSpec,
    LaneClosure,
    RoadWorks,
    SpeedRestriction,
)
from synchro.domain.value_objects import (
    JunctionState,
    LaneState,
    PlannedTrip,
    ScoreWeights,
    TimingLimits,
)
from synchro.errors import DomainValidationError, SimulationError
from synchro.ids import EdgeId, IncidentId, LaneId, TlsId, VehicleId
from tests.fakes.fake_simulator import OPEN_LANE, FakeSimulator, make_network

W_IN, N_IN = EdgeId("w_in"), EdgeId("n_in")
C = TlsId("C")
NETWORK = make_network()


def ids(n: int) -> IncidentId:
    return IncidentId(n)


def manager(trips: Sequence[PlannedTrip] = (), duration: int = 3600) -> IncidentManager:
    return IncidentManager(NETWORK, scenario_duration_sec=duration, planned_trips=lambda: trips)


def push(
    m: IncidentManager, sim: FakeSimulator, t: float, *messages: IncidentMessage
) -> list[IncidentSpec]:
    q: queue.Queue[IncidentMessage] = queue.Queue()
    for message in messages:
        q.put(message)
    return m.apply_pending(q, sim, t)


def effective(sim: FakeSimulator, edge: str, lane: int) -> LaneState:
    return sim.lane_state(LaneId(f"{edge}_{lane}"))


def all_lanes(sim: FakeSimulator) -> dict[LaneId, LaneState]:
    return {LaneId(f"{e}_{i}"): effective(sim, e, i) for e in ("w_in", "n_in") for i in range(2)}


TRIPS = tuple(PlannedTrip((W_IN, EdgeId("e_out")), v) for v in ("car", "wagon", "bus", "car"))


# --------------------------------------------------------------------- apply and exact restore
@pytest.mark.parametrize(
    "incident",
    [
        LaneClosure(incident_id=ids(1), target_edge_id=W_IN, lane_index=1),
        RoadWorks(incident_id=ids(1), target_edge_id=W_IN, duration_sec=300),
        SpeedRestriction(incident_id=ids(1), target_edge_id=W_IN, max_speed_mps=4.0),
        DemandSurge(incident_id=ids(1), target_edge_id=W_IN),
        EmergencyVehicle(incident_id=ids(1), target_edge_id=W_IN),
    ],
    ids=lambda i: type(i).__name__,
)
def test_every_type_applies_and_restores_exactly(incident: IncidentSpec) -> None:
    sim = FakeSimulator()
    before = all_lanes(sim)
    m = manager(TRIPS)
    assert push(m, sim, 0.0, incident) == [incident]
    assert m.active == (incident,)
    assert m.rejected == []
    assert m.clear_expired(299.0, sim) == []
    assert m.clear_expired(300.0, sim) == [incident]
    assert all_lanes(sim) == before
    assert not m.active


def test_what_each_type_changes() -> None:
    sim, m = FakeSimulator(), manager(TRIPS)
    push(m, sim, 0.0, LaneClosure(incident_id=ids(1), target_edge_id=W_IN, lane_index=1))
    assert "passenger" in effective(sim, "w_in", 1).disallowed
    assert effective(sim, "w_in", 0) == OPEN_LANE
    push(m, sim, 0.0, RoadWorks(incident_id=ids(2), target_edge_id=N_IN))
    # works close nothing: one lane is filled with markers, the other only slows
    assert all("passenger" not in effective(sim, "n_in", i).disallowed for i in range(2))
    assert {lane for _, lane, _ in sim.stopped.values()} == {0}
    assert effective(sim, "n_in", 1).max_speed == 6.0
    assert sim.rerouted_around == [N_IN]
    push(m, sim, 0.0, SpeedRestriction(incident_id=ids(3), target_edge_id=EdgeId("e_in")))
    assert effective(sim, "e_in", 0).max_speed == 3.0


def test_speed_restriction_never_raises_the_limit() -> None:
    sim, m = FakeSimulator(), manager()
    push(m, sim, 0, SpeedRestriction(incident_id=ids(1), target_edge_id=W_IN, max_speed_mps=50))
    assert effective(sim, "w_in", 0).max_speed == OPEN_LANE.max_speed


def test_start_time_is_respected() -> None:
    sim, m = FakeSimulator(), manager()
    later = RoadWorks(incident_id=ids(1), target_edge_id=W_IN, start_at_sec=100)
    assert push(m, sim, 50.0, later) == []
    assert push(m, sim, 100.0) == [later]


# --------------------------------------------------------------------------------- dispatch
@dataclass(frozen=True, slots=True, kw_only=True)
class Meteorite(IncidentSpec):
    """An incident type nobody registered a handler for."""


def context(sim: FakeSimulator) -> IncidentContext:
    return IncidentContext(sim, NETWORK, NetworkChanges(sim, {}, ids(9)), tuple, 600)


def test_unknown_type_is_rejected_by_the_fallback() -> None:
    meteorite = Meteorite(incident_id=ids(9), target_edge_id=W_IN)
    with pytest.raises(DomainValidationError, match="No handler for incident type Meteorite"):
        apply_incident(meteorite, context(FakeSimulator()))
    sim, m = FakeSimulator(), manager()
    assert push(m, sim, 0, meteorite) == []
    assert "Meteorite" in m.rejected[0][1]


def test_dispatch_uses_the_runtime_class_not_the_declared_type() -> None:
    # declared as the base type; the LaneClosure handler still runs (Java overloading would not)
    incident: IncidentSpec = LaneClosure(incident_id=ids(1), target_edge_id=W_IN)
    sim = FakeSimulator()
    effect = apply_incident(incident, context(sim))
    assert effect.closed_lanes == 1
    assert "passenger" in effective(sim, "w_in", 0).disallowed


@pytest.mark.parametrize(
    "incident",
    [
        LaneClosure(incident_id=ids(1), target_edge_id=W_IN, lane_index=5),
        RoadWorks(incident_id=ids(1), target_edge_id=EdgeId("nowhere")),
        DemandSurge(incident_id=ids(1), target_edge_id=N_IN),  # no planned traffic there
    ],
    ids=["no-such-lane", "no-such-edge", "unused-edge"],
)
def test_bad_targets_are_rejected_without_changing_anything(incident: IncidentSpec) -> None:
    sim, m = FakeSimulator(), manager(TRIPS)
    before = all_lanes(sim)
    assert push(m, sim, 0, incident) == []
    assert len(m.rejected) == 1
    assert all_lanes(sim) == before and m.active == ()


# ------------------------------------------------------------------------ failure and overlap
class FailsOnSecondLane(FakeSimulator):
    """Breaks half-way through road works, after the first marker."""

    def add_stopped_vehicle(
        self, route_id: str, vtype: str, lane_index: int, position: float
    ) -> VehicleId:
        if self.stopped:
            raise SimulationError("TraCI failed on the second marker")
        return super().add_stopped_vehicle(route_id, vtype, lane_index, position)


def test_a_failure_half_way_leaves_the_network_untouched() -> None:
    sim, m = FailsOnSecondLane(), manager()
    before = all_lanes(sim)
    with pytest.raises(SimulationError, match="second marker"):
        push(m, sim, 0, RoadWorks(incident_id=ids(1), target_edge_id=W_IN))
    assert all_lanes(sim) == before
    assert m.active == ()
    # the claims were released too, so another incident may use the lane
    push(m, sim, 0, LaneClosure(incident_id=ids(2), target_edge_id=W_IN, lane_index=0))
    assert m.rejected == []


def test_the_same_lane_cannot_be_closed_twice() -> None:
    sim, m = FakeSimulator(), manager()
    first = LaneClosure(incident_id=ids(1), target_edge_id=W_IN, duration_sec=100)
    second = LaneClosure(incident_id=ids(2), target_edge_id=W_IN, duration_sec=500)
    push(m, sim, 0, first, second)
    assert [i.incident_id for i, _ in m.rejected] == [2]
    assert "already changed by incident 1" in m.rejected[0][1]
    m.clear_expired(100, sim)
    assert effective(sim, "w_in", 0) == OPEN_LANE


def test_different_attributes_of_one_lane_can_overlap() -> None:
    sim, m = FakeSimulator(), manager()
    before = all_lanes(sim)
    slow = SpeedRestriction(incident_id=ids(1), target_edge_id=W_IN, duration_sec=100)
    shut = LaneClosure(incident_id=ids(2), target_edge_id=W_IN, duration_sec=200)
    push(m, sim, 0, slow, shut)
    assert len(m.active) == 2
    m.clear_expired(100, sim)  # the speed limit comes back, the lane stays closed
    assert effective(sim, "w_in", 0).max_speed == OPEN_LANE.max_speed
    assert "passenger" in effective(sim, "w_in", 0).disallowed
    m.clear_expired(200, sim)
    assert all_lanes(sim) == before


def test_duplicate_id_is_a_conflict() -> None:
    sim, m = FakeSimulator(), manager()
    one = LaneClosure(incident_id=ids(1), target_edge_id=W_IN)
    two = LaneClosure(incident_id=ids(1), target_edge_id=N_IN)
    push(m, sim, 0, one, two)
    assert "already active" in m.rejected[0][1]


def test_clear_request_ends_an_incident_early() -> None:
    sim, m = FakeSimulator(), manager()
    closure = LaneClosure(incident_id=ids(1), target_edge_id=W_IN, duration_sec=999)
    waiting = LaneClosure(incident_id=ids(2), target_edge_id=N_IN, start_at_sec=500)
    push(m, sim, 0, closure, waiting)
    push(m, sim, 10, ClearIncident(ids(1)), ClearIncident(ids(2)))
    assert m.clear_expired(11, sim) == [closure]
    assert effective(sim, "w_in", 0) == OPEN_LANE
    assert push(m, sim, 600) == []  # the scheduled one was cancelled before it started


def test_restore_all_undoes_everything_even_if_one_undo_fails() -> None:
    class StuckLane(FakeSimulator):
        def set_lane_disallowed(self, lane_id: LaneId, classes: Collection[str]) -> None:
            if lane_id.startswith("n_in") and "passenger" not in classes:
                raise SimulationError("cannot reopen")
            super().set_lane_disallowed(lane_id, tuple(classes))

    sim, m = StuckLane(), manager()
    push(
        m,
        sim,
        0,
        LaneClosure(incident_id=ids(1), target_edge_id=W_IN),
        LaneClosure(incident_id=ids(2), target_edge_id=N_IN),
    )
    with pytest.raises(SimulationError, match="not restored"):
        m.restore_all(sim)
    assert effective(sim, "w_in", 0) == OPEN_LANE  # the other one was still restored
    assert m.active == ()


# --------------------------------------------------------------------------- capacity & notes
def test_capacity_factors_follow_the_spec() -> None:
    sim, m = FakeSimulator(), manager()
    push(m, sim, 0, LaneClosure(incident_id=ids(1), target_edge_id=W_IN, lane_index=0))
    assert m.get_capacity_factors(C) == {"W": 0.5}  # 1 - closed/total of 2 lanes
    push(m, sim, 0, LaneClosure(incident_id=ids(2), target_edge_id=W_IN, lane_index=1))
    assert m.get_capacity_factors(C) == {"W": 0.0}
    push(m, sim, 0, RoadWorks(incident_id=ids(3), target_edge_id=N_IN))
    assert m.get_capacity_factors(C)["N"] == 0.5  # one of two lanes
    push(m, sim, 0, SpeedRestriction(incident_id=ids(4), target_edge_id=EdgeId("e_in")))
    assert m.get_capacity_factors(C)["E"] == pytest.approx(3.0 / 13.89)


def test_surge_and_emergency_do_not_change_capacity() -> None:
    sim, m = FakeSimulator(), manager(TRIPS)
    push(m, sim, 0, DemandSurge(incident_id=ids(1), target_edge_id=W_IN))
    push(m, sim, 0, EmergencyVehicle(incident_id=ids(2), target_edge_id=W_IN))
    assert m.get_capacity_factors(C) == {}


def test_controller_reason_mentions_the_incident() -> None:
    sim, m = FakeSimulator(), manager()
    push(m, sim, 0, LaneClosure(incident_id=ids(1), target_edge_id=W_IN, lane_index=1))
    limits = TimingLimits()
    controller = AdaptiveController(
        NETWORK.junction(C), SafetyGuard(limits), limits, ScoreWeights(), incidents=m
    )
    state = JunctionState(C, {"W": 8, "N": 5}, {}, {}, 0, 20.0, 2)
    cmd = controller.decide(state, 0)
    assert "INCIDENT: lane 1 closed on w_in, Arm W capacity 50%" in cmd.reason
    assert (cmd.action, cmd.target_phase) == ("SWITCH", 1)  # 0.5*8 < 5: priority moved


# ------------------------------------------------------------------------ surge and ambulance
def test_surge_adds_the_extra_share_of_traffic() -> None:
    trips = tuple(PlannedTrip((W_IN,), "car") for _ in range(400))  # 400 veh in 1 h
    sim, m = FakeSimulator(), manager(trips, duration=3600)
    push(m, sim, 0, DemandSurge(incident_id=ids(1), target_edge_id=W_IN))  # x2.5
    for t in range(1, 361):  # 6 minutes
        m.maintain(float(t), sim, ())
    assert len(sim.added) == pytest.approx(1.5 * 400 / 10, abs=1)


def test_surge_replaces_wagons_with_cars_and_reuses_routes() -> None:
    sim, m = FakeSimulator(), manager(TRIPS, duration=10)
    push(m, sim, 0, DemandSurge(incident_id=ids(1), target_edge_id=W_IN))
    for t in range(1, 11):
        m.maintain(float(t), sim, ())
    types = {vtype for _, _, vtype in sim.added}
    assert types == {"car", "bus"}
    assert len(sim.routes) == 1


def test_ambulance_is_inserted_and_cleared_on_arrival() -> None:
    sim, m = FakeSimulator(), manager()
    incident = EmergencyVehicle(incident_id=ids(1), target_edge_id=W_IN, duration_sec=999)
    push(m, sim, 0, incident)
    assert [vtype for _, _, vtype in sim.added] == ["ambulance"]
    route = next(iter(sim.routes.values()))
    assert route[0] == "w_in" and route[-1] == "e_out"  # main road in, main road out
    vehicle = VehicleId(f"{next(iter(sim.routes))}.added.0")
    m.maintain(50.0, sim, [vehicle])
    assert m.clear_expired(51.0, sim) == [incident]


def test_blockage_reroutes_periodically() -> None:
    sim, m = FakeSimulator(), manager()
    push(m, sim, 0, RoadWorks(incident_id=ids(1), target_edge_id=W_IN))
    for t in range(1, 31):
        m.maintain(float(t), sim, ())
    assert len(sim.rerouted_around) == 4  # at apply, then at 10, 20, 30
