"""Every incident type applies to a real SUMO and restores it exactly."""

from __future__ import annotations

import queue
from collections.abc import Iterator
from functools import partial
from pathlib import Path

import pytest

from synchro.config import Settings
from synchro.control.controller_factory import ControllerFactory
from synchro.control.incident_manager import IncidentManager, IncidentMessage
from synchro.domain.enums import ControlMode, DemandType
from synchro.domain.incidents import (
    DemandSurge,
    EmergencyVehicle,
    IncidentSpec,
    LaneClosure,
    RoadBlockage,
    SpeedRestriction,
)
from synchro.domain.network_spec import load_network
from synchro.domain.value_objects import LaneState, ScenarioSpec
from synchro.ids import EdgeId, IncidentId, LaneId, RunId
from synchro.runtime.simulation_runner import RunRequest, SimulationRunner
from synchro.sim.demand_generator import DemandGenerator
from synchro.sim.route_files import read_planned_trips
from synchro.sim.sumo_traci_adapter import SumoTraciAdapter
from synchro.sim.traffic_simulator import SimulationConfig

pytestmark = [pytest.mark.sumo, pytest.mark.integration]

EDGE = EdgeId("eb_j2_u")  # on the road J2 -> J3
IID = IncidentId(1)


@pytest.fixture
def world(settings: Settings, tmp_path: Path) -> Iterator[tuple[SumoTraciAdapter, IncidentManager]]:
    isolated = settings.model_copy(update={"runs_dir": tmp_path})
    network = load_network(isolated.networks_dir, "synchro_town")
    scenario = ScenarioSpec("i", "synchro_town", DemandType.ROUTINE, 900, 2026)
    routes = DemandGenerator(isolated).generate_routes(scenario)
    adapter = SumoTraciAdapter(isolated)
    adapter.start(SimulationConfig(network, (routes,), seed=2026, end_time_sec=900))
    manager = IncidentManager(
        network, scenario_duration_sec=900, planned_trips=partial(read_planned_trips, [routes])
    )
    try:
        for _ in range(60):
            adapter.step()
        yield adapter, manager
    finally:
        adapter.close()


def snapshot(adapter: SumoTraciAdapter) -> dict[LaneId, LaneState]:
    return {lane: adapter.lane_state(lane) for lane in adapter.edge_lanes(EDGE)}


def apply(manager: IncidentManager, adapter: SumoTraciAdapter, incident: IncidentSpec) -> None:
    pending: queue.Queue[IncidentMessage] = queue.Queue()
    pending.put(incident)
    assert manager.apply_pending(pending, adapter, 60.0) == [incident], manager.rejected


@pytest.mark.parametrize(
    ("incident", "changes_lanes"),
    [
        (LaneClosure(incident_id=IID, target_edge_id=EDGE, lane_index=1), True),
        (RoadBlockage(incident_id=IID, target_edge_id=EDGE), True),
        (SpeedRestriction(incident_id=IID, target_edge_id=EDGE, max_speed_mps=4.0), True),
        (DemandSurge(incident_id=IID, target_edge_id=EDGE), False),
        (EmergencyVehicle(incident_id=IID, target_edge_id=EDGE), False),
    ],
    ids=["closure", "blockage", "speed", "surge", "ambulance"],
)
def test_apply_then_restore_is_exact(
    world: tuple[SumoTraciAdapter, IncidentManager],
    incident: IncidentSpec,
    changes_lanes: bool,
) -> None:
    adapter, manager = world
    before = snapshot(adapter)
    apply(manager, adapter, incident)
    assert (snapshot(adapter) != before) is changes_lanes
    for t in range(61, 91):  # run with the incident in effect
        report = adapter.step()
        manager.maintain(float(t), adapter, [c.vehicle_id for c in report.completed])
    assert manager.restore_all(adapter) == [incident]
    assert snapshot(adapter) == before
    for _ in range(30):  # SUMO still runs normally afterwards
        adapter.step()


def test_surge_inserts_vehicles(world: tuple[SumoTraciAdapter, IncidentManager]) -> None:
    adapter, manager = world
    apply(manager, adapter, DemandSurge(incident_id=IID, target_edge_id=EDGE, severity=4.0))
    for t in range(61, 361):
        adapter.step()
        manager.maintain(float(t), adapter, ())
    surge_vehicles = [
        f.vehicle_id for f in adapter.vehicle_frames() if f.vehicle_id.startswith("surge_")
    ]
    assert surge_vehicles


def test_scheduled_incidents_in_a_full_run(settings: Settings, tmp_path: Path) -> None:
    isolated = settings.model_copy(update={"runs_dir": tmp_path})
    network = load_network(isolated.networks_dir, "synchro_town")
    scenario = ScenarioSpec(
        "i", "synchro_town", DemandType.ROUTINE, 600, 2026, coordination_enabled=True
    )
    routes = DemandGenerator(isolated).generate_routes(scenario)
    incidents = (
        RoadBlockage(incident_id=IncidentId(1), target_edge_id=EDGE, start_at_sec=100,
                     duration_sec=200),
        LaneClosure(incident_id=IncidentId(2), target_edge_id=EdgeId("wb_j3_u"), lane_index=1,
                    start_at_sec=120, duration_sec=1000),  # still active at the end
        EmergencyVehicle(incident_id=IncidentId(3), target_edge_id=EdgeId("eb_p3_j3"),
                         start_at_sec=350, duration_sec=250),
    )  # fmt: skip
    runner = SimulationRunner(
        RunRequest(RunId(1), scenario, ControlMode.ADAPTIVE, incidents=incidents),
        network,
        [routes],
        SumoTraciAdapter(isolated),
        ControllerFactory.from_settings(isolated),
        isolated.timing,
        log_dir=tmp_path / "log",
    )
    summary = runner.execute()
    events = [(int(e.time_sec), e.incident.incident_id, e.state) for e in
              runner.collector.incident_events]  # fmt: skip
    assert (100, 1, "applied") in events and (300, 1, "cleared") in events
    assert (120, 2, "applied") in events and (600, 2, "cleared") in events
    assert any(i == 3 and s == "cleared" for _, i, s in events)  # the ambulance arrived
    assert any("INCIDENT" in d.reason for d in runner.collector.decisions)
    assert summary.vehicles_completed > 100
    assert "Error" not in (tmp_path / "log" / "sumo.log").read_text(encoding="utf-8")
