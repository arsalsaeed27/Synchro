"""Real SUMO: vehicles never share road, never enter a blocked stretch, and car parks never overfill."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Callable

import pytest

from synchro.config import Settings
from synchro.control.controller_factory import ControllerFactory
from synchro.control.live_accidents import View
from synchro.demand_profile import minutes
from synchro.domain.enums import ControlMode, DemandType
from synchro.domain.incidents import IncidentSpec, RoadWorks
from synchro.domain.network_spec import load_network
from synchro.domain.value_objects import RunSummary, ScenarioSpec
from synchro.ids import EdgeId, IncidentId, RunId
from synchro.runtime.events import RunEventListener, StepSnapshot
from synchro.runtime.simulation_runner import RunRequest, SimulationRunner
from synchro.sim.demand_generator import DemandGenerator
from synchro.sim.sumo_traci_adapter import SumoTraciAdapter

pytestmark = pytest.mark.sumo

WORKS_EDGE = "wb_e_j3"


class Inspector(RunEventListener):
    """Measures every step of a run."""

    def __init__(self, sim: SumoTraciAdapter) -> None:
        self.sim = sim
        self.overlaps: list[tuple[float, str, str, str, float]] = []
        self.inside_works: set[str] = set()
        self.parked_max: dict[str, int] = {}
        self.long_parked: set[str] = set()
        self.shared_spaces = 0
        self.wrecks: set[str] = set()
        self._stretch: tuple[float, float] | None = None
        self._before: set[str] = set()

    def on_step(self, snapshot: StepSnapshot) -> None:
        v = self.sim._conn.vehicle
        lanes: dict[str, list[tuple[float, float, str]]] = {}
        parked: list[tuple[float, float]] = []
        markers = []
        for vid in v.getIDList():
            lane, kind = v.getLaneID(vid), v.getTypeID(vid)
            if v.isStoppedParking(vid):
                parked.append(v.getPosition(vid))
                if v.getLength(vid) > 5:
                    self.long_parked.add(vid)
                continue
            if not lane:
                continue
            if kind == "wreck":
                self.wrecks.add(vid)
            lanes.setdefault(lane, []).append((v.getLanePosition(vid), v.getLength(vid), vid))
            if kind == "works":
                markers.append(v.getLanePosition(vid))
        for lane, queue in lanes.items():
            queue.sort()
            for (back_pos, _, back), (front_pos, length, front) in zip(
                queue, queue[1:], strict=False
            ):
                gap = front_pos - length - back_pos
                if gap < -0.05:
                    self.overlaps.append((snapshot.time_sec, lane, back, front, gap))
        # one vehicle per parking space
        spots = [(round(x, 1), round(y, 1)) for x, y in parked]
        self.shared_spaces += len(spots) - len(set(spots))
        for area in self.sim._conn.parkingarea.getIDList():
            count = self.sim._conn.parkingarea.getVehicleCount(area)
            self.parked_max[area] = max(self.parked_max.get(area, 0), count)
        self._watch_works(lanes, markers)

    def _watch_works(
        self, lanes: dict[str, list[tuple[float, float, str]]], markers: list[float]
    ) -> None:
        blocked = lanes.get(f"{WORKS_EDGE}_0", [])
        if len(markers) < 8:  # not (all) set up yet
            return
        if self._stretch is None:
            self._stretch = (min(markers) - 4.3, max(markers))
            self._before = {vid for _, _, vid in blocked}  # already there when it began
            return
        low, high = self._stretch
        v = self.sim._conn.vehicle
        for position, _, vid in blocked:
            if low < position <= high and v.getTypeID(vid) != "works" and vid not in self._before:
                self.inside_works.add(vid)

    def on_run_end(self, summary: RunSummary) -> None:
        pass


def drive(
    incidents: tuple[IncidentSpec, ...] = (),
    clock: str = "07:05",
    duration: int = 900,
    before: Callable[[SimulationRunner], None] | None = None,
    live: bool = False,
) -> tuple[Inspector, RunSummary]:
    settings = Settings()
    network = load_network(settings.networks_dir, "synchro_town")
    scenario = ScenarioSpec(
        "o", "synchro_town", DemandType.RUSH_HOUR, duration, 2026, start_min=minutes(clock)
    )
    sim = SumoTraciAdapter(settings)
    inspector = Inspector(sim)
    runner = SimulationRunner(
        RunRequest(
            RunId(1), scenario, ControlMode.ADAPTIVE, incidents=incidents, live_accidents=live
        ),
        network,
        [DemandGenerator(settings).generate_routes(scenario)],
        sim,
        ControllerFactory.from_settings(settings),
        settings.timing,
        listeners=[inspector],
    )
    if before:
        before(runner)
    return inspector, runner.execute()


def test_no_overlap_no_entry_into_works_and_no_overfull_car_park() -> None:
    works = RoadWorks(incident_id=IncidentId(1), target_edge_id=EdgeId(WORKS_EDGE), start_at_sec=30)
    seen, summary = drive((works,))
    assert seen.overlaps == []
    assert seen.inside_works == set()
    capacity = {
        a.attrib["id"]: len(a.findall("space"))
        for a in ET.parse(
            load_network(Settings().networks_dir, "synchro_town").folder / "stops.add.xml"
        ).iter("parkingArea")
    }
    assert seen.parked_max and all(n <= capacity[a] for a, n in seen.parked_max.items())
    assert seen.long_parked == set() and seen.shared_spaces == 0
    assert summary.vehicles_entered == (
        summary.vehicles_completed + summary.vehicles_on_map + summary.vehicles_towed
    )


def test_a_watched_run_has_live_accidents_that_are_towed_and_counted() -> None:
    def watch_everything(runner: SimulationRunner) -> None:
        assert runner.accidents is not None
        runner.accidents.view = View(410, 300, 2000)

    seen, summary = drive(clock="17:00", duration=1500, before=watch_everything, live=True)
    assert seen.wrecks and summary.vehicles_towed >= 1
    assert summary.vehicles_entered == (
        summary.vehicles_completed + summary.vehicles_on_map + summary.vehicles_towed
    )
