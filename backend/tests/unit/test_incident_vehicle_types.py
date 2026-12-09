"""Incident vehicle types: defined by the build, and never fatal when missing."""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from synchro.config import Settings
from synchro.control.controller_factory import ControllerFactory
from synchro.control.incident_effects import INCIDENT_VEHICLE_TYPES
from synchro.domain.enums import ControlMode, DemandType
from synchro.domain.incidents import Breakdown, IncidentSpec
from synchro.domain.network_spec import load_network
from synchro.domain.value_objects import ScenarioSpec
from synchro.ids import EdgeId, IncidentId, RunId
from synchro.runtime.events import RunEventListener, StepSnapshot
from synchro.runtime.simulation_runner import RunRequest, SimulationRunner
from tests.fakes.fake_simulator import FakeSimulator

SUMO = Path(__file__).resolve().parents[3] / "sumo"


def defined(path: Path) -> set[str]:
    return {t.attrib["id"] for t in ET.parse(path).getroot().iter("vType")}


def test_synchro_town_defines_every_incident_vehicle_type() -> None:
    town = load_network(Settings(_env_file=None).networks_dir, "synchro_town")
    assert set(INCIDENT_VEHICLE_TYPES) <= defined(town.vtypes_file)


def test_rebuilding_keeps_the_types(tmp_path: Path) -> None:
    """The file is generated: what only exists in the output is lost at the next build."""
    sys.path.insert(0, str(SUMO / "build"))
    try:
        from build_networks import write_vtypes  # type: ignore[import-not-found]
    finally:
        sys.path.pop(0)
    built = write_vtypes(tmp_path)
    assert set(INCIDENT_VEHICLE_TYPES) <= defined(built)
    committed = SUMO / "networks" / "common" / "vtypes.add.xml"
    assert built.read_text(encoding="utf-8") == committed.read_text(encoding="utf-8")


class Refusals(RunEventListener):
    def __init__(self) -> None:
        self.reasons: list[str] = []
        self.finished = False

    def on_step(self, snapshot: StepSnapshot) -> None:
        pass

    def on_run_end(self, summary: object) -> None:
        self.finished = True

    def on_incident_rejected(self, incident: IncidentSpec, reason: str) -> None:
        self.reasons.append(reason)


def test_a_missing_type_skips_the_incident_and_the_run_completes() -> None:
    settings = Settings(_env_file=None)
    network = load_network(settings.networks_dir, "synchro_town")
    sim = FakeSimulator(types=frozenset({"car"}))  # no "breakdown"
    listener = Refusals()
    incident = Breakdown(
        incident_id=IncidentId(1), target_edge_id=EdgeId("eb_j3_e"), start_at_sec=5
    )
    runner = SimulationRunner(
        RunRequest(
            RunId(1),
            ScenarioSpec("t", "synchro_town", DemandType.ROUTINE, 60, 1),
            ControlMode.FIXED_TIMER,
            incidents=(incident,),
        ),
        network,
        [],
        sim,
        ControllerFactory.from_settings(settings),
        settings.timing,
        listeners=[listener],
    )
    runner.execute()
    assert listener.finished and not sim.stopped
    assert listener.reasons == ["Vehicle type 'breakdown' is not defined for this network"]
