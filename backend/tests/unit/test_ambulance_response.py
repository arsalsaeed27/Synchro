"""An ambulance is sent to an accident after a delay, and the accident clears sooner."""

from __future__ import annotations

import queue

from synchro.config import Settings
from synchro.control.incident_manager import IncidentManager, IncidentMessage
from synchro.domain.incidents import Accident
from synchro.domain.network_spec import load_network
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
    manager.maintain(arrival, sim, ())
    assert manager.run_notes[-1]["type"] == "AMBULANCE_ARRIVED"
    end = arrival + (accident.end_at_sec - arrival) * (1 - CLEARS_SOONER_SHARE)
    assert manager.clear_expired(end - 1, sim) == []
    assert manager.clear_expired(end, sim) == [accident]
    assert sim.sent_home and sim.sent_home[0][1] != "eb_j3_e"  # off to an exit
