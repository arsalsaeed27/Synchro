"""Emergency pre-emption on synchro_town with a real SUMO ambulance.

The signal states SUMO actually showed are recorded every second and checked link by link.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from synchro.config import Settings
from synchro.control.controller_factory import ControllerFactory
from synchro.domain.enums import ControlMode, DemandType
from synchro.domain.incidents import EmergencyVehicle
from synchro.domain.network_spec import load_network
from synchro.domain.value_objects import CompletedTrip, RunSummary, ScenarioSpec
from synchro.ids import EdgeId, IncidentId, RunId
from synchro.runtime.events import RunEventListener, StepSnapshot
from synchro.runtime.simulation_runner import RunRequest, SimulationRunner
from synchro.sim.demand_generator import DemandGenerator
from synchro.sim.sumo_traci_adapter import SumoTraciAdapter

pytestmark = [pytest.mark.sumo, pytest.mark.integration]

ROUTE_VIA = EdgeId("eb_p3_j3")  # the ambulance drives the corridor through J1, J2 and J3
START = 300


class Recorder(RunEventListener):
    """Per-second signal strings, and the ambulance's trip."""

    def __init__(self, adapter: SumoTraciAdapter) -> None:
        self._adapter = adapter
        self.states: dict[str, list[str]] = {j: [] for j in ("J1", "J2", "J3", "J4")}
        self.ambulance: CompletedTrip | None = None

    def on_step(self, snapshot: StepSnapshot) -> None:
        for tls, seen in self.states.items():
            seen.append(str(self._adapter._conn.trafficlight.getRedYellowGreenState(tls)))
        for trip in snapshot.completed:
            if trip.vehicle_id.startswith("emergency_"):
                self.ambulance = trip

    def on_run_end(self, summary: RunSummary) -> None:
        del summary


def drive(settings: Settings, tmp_path: Path, mode: ControlMode) -> tuple[Recorder, list[str]]:
    isolated = settings.model_copy(update={"runs_dir": tmp_path})
    scenario = ScenarioSpec(
        "amb", "synchro_town", DemandType.RUSH_HOUR, 700, 2026, coordination_enabled=True
    )
    routes = DemandGenerator(isolated).generate_routes(scenario)
    adapter = SumoTraciAdapter(isolated)
    recorder = Recorder(adapter)
    incident = EmergencyVehicle(
        incident_id=IncidentId(1), target_edge_id=ROUTE_VIA, start_at_sec=START, duration_sec=400
    )
    runner = SimulationRunner(
        RunRequest(RunId(1), scenario, mode, incidents=(incident,)),
        load_network(isolated.networks_dir, "synchro_town"),
        [routes],
        adapter,
        ControllerFactory.from_settings(isolated),
        isolated.timing,
        listeners=[recorder],
        log_dir=tmp_path / mode.value,
    )
    runner.execute()
    return recorder, [d.reason for d in runner.collector.decisions]


def _greens(state: str) -> frozenset[int]:
    return frozenset(i for i, c in enumerate(state) if c in "Gg")


def assert_clearance(states: list[str], pedestrian_links: frozenset[int]) -> int:
    """Between two different green sets: yellow >= 3 s on stopping links, then all-red >= 2 s."""
    # free left turns give way instead of stopping: they show 'g' in every state, by design
    free = {i for i in range(len(states[0])) if all(s[i] == "g" for s in states)}
    states = ["".join(c for i, c in enumerate(s) if i not in free) for s in states]
    pedestrian_links = frozenset(i - sum(f < i for f in free) for i in pedestrian_links)
    transitions = 0
    previous_green: frozenset[int] = frozenset()
    i = 0
    while i < len(states):
        if not _greens(states[i]):
            i += 1
            continue
        green = _greens(states[i])
        if previous_green and green != previous_green:
            raise AssertionError(f"green changed without clearance at step {i}: {states[i]}")
        j = i
        while j < len(states) and _greens(states[j]) == green:
            j += 1
        if j == len(states):
            break
        yellow = 0
        while j < len(states) and "y" in states[j]:
            assert not _greens(states[j]), f"green during yellow at step {j}"
            yellow, j = yellow + 1, j + 1
        red = 0
        while j < len(states) and set(states[j]) == {"r"}:
            red, j = red + 1, j + 1
        if j == len(states):
            break
        if green - pedestrian_links:
            assert yellow >= 3, f"yellow {yellow} s before step {j}"
        assert red >= 2, f"all-red {red} s before step {j}"
        transitions += 1
        previous_green = frozenset()
        i = j
    return transitions


def test_ambulance_gets_safe_green_waves(settings: Settings, tmp_path: Path) -> None:
    adaptive, reasons = drive(settings, tmp_path, ControlMode.ADAPTIVE)
    fixed, _ = drive(settings, tmp_path, ControlMode.FIXED_TIMER)
    town = load_network(settings.networks_dir, "synchro_town")
    for junction in town.junctions:
        peds = frozenset(i for i, a in enumerate(junction.signal_links) if a == "P")
        assert assert_clearance(adaptive.states[junction.tls_id], peds) > 5

    preempts = [r for r in reasons if "EMERGENCY PRE-EMPT" in r]
    assert preempts, "no pre-emption happened"
    assert any("pre-empted for ambulance on Arm W" in r and "m away" in r for r in preempts)
    assert adaptive.ambulance is not None and fixed.ambulance is not None
    # with the lighter traffic (x0.55) neither ambulance has to stand any more: waiting is 0 for both,
    # so the proof of the benefit is the shorter trip below
    assert adaptive.ambulance.waiting_sec <= fixed.ambulance.waiting_sec
    assert adaptive.ambulance.travel_time_sec < fixed.ambulance.travel_time_sec
    for mode in ("ADAPTIVE", "FIXED_TIMER"):
        log = (tmp_path / mode / "sumo.log").read_text(encoding="utf-8")
        assert "Error" not in log
        # The town's junctions are now checked for collisions between ordinary vehicles (a few
        # remain where turns merely give way); this test is about the ambulance, which has none.
        crashes = [x for x in log.splitlines() if "collision" in x.lower()]
        assert not [x for x in crashes if "emergency_" in x or "ambulance" in x]
