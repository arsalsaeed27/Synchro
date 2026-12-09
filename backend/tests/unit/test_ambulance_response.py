"""An ambulance is sent to an accident after a delay, and the accident clears sooner."""

from __future__ import annotations

import queue

from synchro.config import Settings
from synchro.control.incident_manager import IncidentManager, IncidentMessage
from synchro.domain.incidents import Accident
from synchro.domain.network_spec import load_network
from synchro.errors import SimulatorCommandError
from synchro.ids import EdgeId, IncidentId
from synchro.response_config import CLEARS_SOONER_SHARE, DISPATCH_DELAY_SEC
from tests.fakes.fake_simulator import FakeSimulator


def test_dispatch_after_the_delay_then_arrival_shortens_the_accident() -> None:
    network = load_network(Settings(_env_file=None).networks_dir, "synchro_town")
    sim = FakeSimulator()
    manager = IncidentManager(network, scenario_duration_sec=900)
    accident = Accident(
        incident_id=IncidentId(1),
        target_edge_id=EdgeId("eb_j3_e"),
        start_at_sec=10,
        duration_sec=300,
    )
    messages: queue.Queue[IncidentMessage] = queue.Queue()
    messages.put(accident)
    manager.apply_pending(messages, sim, 10)

    manager.maintain(10 + DISPATCH_DELAY_SEC - 1, sim, ())
    assert not sim.added  # not yet
    manager.maintain(10 + DISPATCH_DELAY_SEC, sim, ())
    assert [n["type"] for n in manager.run_notes] == ["AMBULANCE_DISPATCHED"]
    assert sim.parked_beside and sim.parked_beside[0][1] == "eb_j3_e"  # beside the accident

    sim.arrived = True
    arrival = 10 + DISPATCH_DELAY_SEC + 40
    manager.maintain(arrival - 1, sim, ())  # first it is noticed on the road
    manager.maintain(arrival, sim, ())
    assert manager.run_notes[-1]["type"] == "AMBULANCE_ARRIVED"
    end = arrival + (accident.end_at_sec - arrival) * (1 - CLEARS_SOONER_SHARE)
    assert manager.clear_expired(end - 1, sim) == []
    assert manager.clear_expired(end, sim) == [accident]
    # off through a real exit (this road ends at the map's edge, so it is its own exit)
    assert sim.sent_home and sim.sent_home[0][1] in {str(s.edge) for s in network.sinks}


def test_the_ambulance_never_turns_round_and_stops_on_a_car_lane() -> None:
    network = load_network(Settings(_env_file=None).networks_dir, "synchro_town")
    manager = IncidentManager(network, scenario_duration_sec=900)
    # eastbound traffic reaches Boulevard School ahead; going round would need a U-turn
    assert manager._clean_route(EdgeId("eb_p2_j2"), EdgeId("wb_j2_p1")) is None
    for entrance, _ in manager._depots():
        route = manager._clean_route(entrance, EdgeId("eb_j3_e"))
        if route is not None:
            assert route[-1] == "eb_j3_e" and route[0] == entrance
    sim = FakeSimulator()
    accident = Accident(
        incident_id=IncidentId(2),
        target_edge_id=EdgeId("j2s_out"),
        start_at_sec=0,
        duration_sec=300,
    )
    messages: queue.Queue[IncidentMessage] = queue.Queue()
    messages.put(accident)
    manager.apply_pending(messages, sim, 0)
    manager.maintain(DISPATCH_DELAY_SEC, sim, ())
    ((_, _, _),) = [(v, e, p) for v, e, p in sim.parked_beside]
    kinds = [n["type"] for n in manager.run_notes]
    assert kinds == ["AMBULANCE_DISPATCHED"] and manager.run_notes[0]["point"]
    manager.maintain(DISPATCH_DELAY_SEC + 1, sim, ())
    sim.arrived = True
    manager.maintain(DISPATCH_DELAY_SEC + 29, sim, ())
    manager.maintain(DISPATCH_DELAY_SEC + 30, sim, ())
    manager.clear_expired(10_000, sim)
    assert [n["type"] for n in manager.run_notes] == [
        "AMBULANCE_DISPATCHED",
        "AMBULANCE_STARTED",
        "AMBULANCE_ARRIVED",
        "AMBULANCE_DEPARTED",
    ]


class RefusesTheStop(FakeSimulator):
    def stop_beside(self, vehicle_id: str, edge_id: str, position: float, lane_index: int) -> None:  # type: ignore[override]
        raise SimulatorCommandError("not allowed to stop on lane")


def test_a_refused_command_drops_the_response_and_the_run_goes_on() -> None:
    network = load_network(Settings(_env_file=None).networks_dir, "synchro_town")
    sim = RefusesTheStop()
    manager = IncidentManager(network, scenario_duration_sec=900)
    accident = Accident(
        incident_id=IncidentId(3),
        target_edge_id=EdgeId("eb_j3_e"),
        start_at_sec=0,
        duration_sec=300,
    )
    messages: queue.Queue[IncidentMessage] = queue.Queue()
    messages.put(accident)
    manager.apply_pending(messages, sim, 0)
    manager.maintain(DISPATCH_DELAY_SEC, sim, ())  # must not raise
    assert manager.run_notes[-1]["type"] == "INCIDENT_FAILED"
    assert "not allowed" in str(manager.run_notes[-1]["reason"])
    manager.maintain(DISPATCH_DELAY_SEC + 5, sim, ())  # and nothing is retried
    assert manager.active == (accident,)


class _Standing:
    """Just enough of a simulator for ``IncidentManager._arrived``."""

    def __init__(self, stopped: bool, progress: tuple[str, float, float] | None) -> None:
        self._stopped, self._progress = stopped, progress

    def vehicle_stopped(self, vehicle: str) -> bool:
        return self._stopped

    def vehicle_progress(self, vehicle: str) -> tuple[str, float, float] | None:
        return self._progress


def _arrived(sim: _Standing) -> bool:
    from types import SimpleNamespace

    from synchro.control.incident_manager import IncidentManager

    responder = SimpleNamespace(vehicle="ambulance_1", edge="j1s_out", stop_pos=186.0)
    return IncidentManager._arrived(responder, sim)  # type: ignore[arg-type]


def test_an_ambulance_waiting_in_the_queue_near_its_stop_has_arrived() -> None:
    # BUG-032: it stood 8 m short of the stop (cars on the stop position) and never "arrived"
    assert _arrived(_Standing(False, ("j1s_out", 178.0, 0.0)))
    assert _arrived(_Standing(False, ("j1s_out", 147.0, 0.2)))  # 39 m short: still arrived
    assert not _arrived(_Standing(False, ("j1s_out", 140.0, 0.0)))  # 46 m short: not yet
    assert not _arrived(_Standing(False, ("j1s_out", 178.0, 6.0)))  # still moving
    assert not _arrived(_Standing(False, ("j2n_in", 178.0, 0.0)))  # another road
    assert not _arrived(_Standing(False, None))  # not on the map
    assert _arrived(_Standing(True, None))  # stopped at its stop
