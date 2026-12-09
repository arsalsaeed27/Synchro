"""Real SUMO: the errors seen in earlier runs stay fixed. Each run's SUMO log has no Error line."""

from __future__ import annotations

from pathlib import Path

import pytest

from synchro.config import Settings
from synchro.control.controller_factory import ControllerFactory
from synchro.demand_profile import minutes
from synchro.domain.enums import ControlMode, DemandType
from synchro.domain.incidents import Accident, Breakdown, RoadWorks
from synchro.domain.network_spec import load_network
from synchro.domain.value_objects import ScenarioSpec
from synchro.ids import EdgeId, IncidentId, RunId
from synchro.runtime.events import RunEventListener
from synchro.runtime.simulation_runner import RunRequest, SimulationRunner
from synchro.sim.demand_generator import DemandGenerator
from synchro.sim.sumo_traci_adapter import SumoTraciAdapter

pytestmark = pytest.mark.sumo


class Notes(RunEventListener):
    def __init__(self) -> None:
        self.notes: list[dict[str, object]] = []
        self.finished = False

    def on_step(self, snapshot: object) -> None:
        pass

    def on_run_note(self, note: dict[str, object]) -> None:
        self.notes.append(note)

    def on_run_end(self, summary: object) -> None:
        self.finished = True


def drive(tmp_path: Path, incidents: tuple[object, ...], seconds: int = 420) -> Notes:
    settings = Settings()
    scenario = ScenarioSpec(
        "c", "synchro_town", DemandType.ROUTINE, seconds, 2026, start_min=minutes("17:00")
    )
    notes = Notes()
    runner = SimulationRunner(
        RunRequest(RunId(1), scenario, ControlMode.ADAPTIVE, incidents=incidents),  # type: ignore[arg-type]
        load_network(settings.networks_dir, "synchro_town"),
        [DemandGenerator(settings).generate_routes(scenario)],
        SumoTraciAdapter(settings),
        ControllerFactory.from_settings(settings),
        settings.timing,
        listeners=[notes],
        log_dir=tmp_path,
    )
    runner.execute()
    assert notes.finished
    log = (tmp_path / "sumo.log").read_text(encoding="utf-8", errors="replace")
    assert "Error" not in log, [line for line in log.splitlines() if "Error" in line][:3]
    return notes


def test_breakdown_and_works_start_and_end_without_a_sumo_error(tmp_path: Path) -> None:
    """Invalid type 'breakdown'; and 'subscription to remove was not found'."""
    drive(
        tmp_path,
        (
            Breakdown(
                incident_id=IncidentId(1),
                target_edge_id=EdgeId("eb_j3_e"),
                start_at_sec=20,
                duration_sec=60,
            ),
            RoadWorks(
                incident_id=IncidentId(2),
                target_edge_id=EdgeId("wb_e_j3"),
                start_at_sec=30,
                duration_sec=80,
            ),
        ),
    )


def test_an_accident_on_a_school_road_gets_its_ambulance(tmp_path: Path) -> None:
    """'not allowed to stop on lane j2s_out_0': that lane is the pavement."""
    accident = Accident(
        incident_id=IncidentId(3),
        target_edge_id=EdgeId("j2s_out"),
        start_at_sec=20,
        duration_sec=260,
        lane_index=1,
    )
    notes = drive(tmp_path, (accident,))
    kinds = [str(n["type"]) for n in notes.notes]
    assert kinds[:3] == ["AMBULANCE_DISPATCHED", "AMBULANCE_STARTED", "AMBULANCE_ARRIVED"]
    assert "AMBULANCE_DEPARTED" in kinds
