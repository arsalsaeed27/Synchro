"""End-to-end with a real SUMO: committed networks load, routes are deterministic, runs work."""

from __future__ import annotations

import subprocess
from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest

from synchro.config import Settings
from synchro.control.controller_factory import ControllerFactory
from synchro.domain.enums import ControlMode, DemandType
from synchro.domain.network_spec import load_network
from synchro.domain.value_objects import RunSummary, ScenarioSpec
from synchro.ids import RunId, TlsId
from synchro.runtime.events import RunEventListener, StepSnapshot
from synchro.runtime.simulation_runner import RunRequest, SimulationRunner
from synchro.sim.demand_generator import DemandGenerator
from synchro.sim.sumo_traci_adapter import SumoTraciAdapter
from synchro.sim.traffic_simulator import SimulationConfig

pytestmark = [pytest.mark.sumo, pytest.mark.integration]


@pytest.fixture
def isolated(settings: Settings, tmp_path: Path) -> Iterator[Settings]:
    """Real SUMO and committed networks, but routes/logs in a temp folder."""
    yield settings.model_copy(update={"runs_dir": tmp_path / "runs"})


@pytest.mark.parametrize("name", ["demo_junction", "synchro_town", "murree_road"])
def test_network_loads_without_errors_or_warnings(settings: Settings, name: str) -> None:
    network = load_network(settings.networks_dir, name)
    result = subprocess.run(
        [str(settings.sumo_binary("sumo")), "-c", str(network.sumocfg), "--end", "60"],
        capture_output=True,
        text=True,
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "Error" not in output and "Warning" not in output, output


def test_route_files_are_byte_identical(isolated: Settings) -> None:
    scenario = ScenarioSpec("det", "synchro_town", DemandType.SCHOOL_DISMISSAL, 1200, 99)
    gen = DemandGenerator(isolated)
    first = gen.generate_routes(scenario).read_bytes()
    second = gen.generate_routes(scenario).read_bytes()
    assert first == second
    text = first.decode("utf-8")
    assert "<person" in text and 'busStop="ws_' in text
    assert "<vType" not in text and "generated on" not in text  # BUG-003 / BUG-004 regressions
    other = ScenarioSpec("det", "synchro_town", DemandType.SCHOOL_DISMISSAL, 1200, 100)
    assert gen.generate_routes(other).read_bytes() != first


def run(
    settings: Settings,
    scenario: ScenarioSpec,
    mode: ControlMode,
    listeners: Sequence[RunEventListener] = (),
) -> SimulationRunner:
    routes = DemandGenerator(settings).generate_routes(scenario)
    runner = SimulationRunner(
        RunRequest(RunId(1), scenario, mode),
        load_network(settings.networks_dir, scenario.network),
        [routes],
        SumoTraciAdapter(settings),
        ControllerFactory.from_settings(settings),
        settings.timing,
        listeners=listeners,
        log_dir=settings.runs_dir / "logs" / mode.value,
    )
    runner.execute()
    return runner


@pytest.mark.parametrize("mode", list(ControlMode))
def test_demo_junction_300_s(isolated: Settings, mode: ControlMode) -> None:
    scenario = ScenarioSpec("e2e", "demo_junction", DemandType.RUSH_HOUR, 300, 2026)
    runner = run(isolated, scenario, mode)
    summary = runner.collector.final
    assert isinstance(summary, RunSummary)
    assert summary.vehicles_completed > 50
    assert summary.avg_travel_time_sec > 40  # 600 m at <= 15 m/s plus signal delay
    assert len(runner.collector.snapshots) == 30
    switches = [d for d in runner.collector.decisions if d.action == "SWITCH"]
    assert switches, "signals never changed"
    for d in switches:
        assert 10 <= d.green_sec <= 60
        if mode is ControlMode.FIXED_TIMER:
            assert d.green_sec == 40
    assert max(s.queue_length for s in runner.collector.snapshots) > 0  # detectors see traffic
    log_text = (isolated.runs_dir / "logs" / mode.value / "sumo.log").read_text(encoding="utf-8")
    assert "Error" not in log_text


def test_school_crossing_pedestrians_get_the_walk_phase(isolated: Settings) -> None:
    scenario = ScenarioSpec("ped", "synchro_town", DemandType.SCHOOL_DISMISSAL, 900, 5)
    runner = run(isolated, scenario, ControlMode.ADAPTIVE)  # window starts at 225 s
    walk = [
        d
        for d in runner.collector.decisions
        if d.tls_id == TlsId("J2") and d.action == "SWITCH" and d.to_phase == 2
    ]
    assert walk, "waiting pedestrians never got a WALK phase"
    assert all(d.sim_time_sec >= 225 for d in walk)  # no pedestrians before the window


class PedWaits(RunEventListener):
    """Longest pedestrian wait seen at each junction."""

    def __init__(self) -> None:
        self.longest = 0.0

    def on_step(self, snapshot: StepSnapshot) -> None:
        for state in snapshot.junctions.values():
            self.longest = max(self.longest, state.walk_wait_sec)

    def on_run_end(self, summary: RunSummary) -> None:
        del summary


@pytest.mark.parametrize("seed", [5, 2026])
def test_real_pedestrians_never_wait_past_the_limit(isolated: Settings, seed: int) -> None:
    scenario = ScenarioSpec("ped", "synchro_town", DemandType.SCHOOL_DISMISSAL, 1800, seed)
    listener = PedWaits()
    run(isolated, scenario, ControlMode.ADAPTIVE, listeners=[listener])
    bound = isolated.timing.ped_max_wait + isolated.timing.clearance
    assert 0 < listener.longest <= bound, listener.longest


def test_coordinated_corridor_run(isolated: Settings) -> None:
    scenario = ScenarioSpec(
        "corridor", "synchro_town", DemandType.UNEVEN, 900, 2026, coordination_enabled=True
    )
    network = load_network(isolated.networks_dir, "synchro_town")
    runner = run(isolated, scenario, ControlMode.ADAPTIVE)
    assert runner.coordination is not None
    waves = [d for d in runner.collector.decisions if "GREEN WAVE" in d.reason]
    assert {d.tls_id for d in waves} >= {"J1", "J2", "J3"}  # all along the corridor
    assert runner.collector.final is not None
    assert runner.collector.final.vehicles_completed > 200
    assert len(network.links) >= 4
    text = (isolated.runs_dir / "logs" / "ADAPTIVE" / "sumo.log").read_text(encoding="utf-8")
    assert "Error" not in text and "Teleporting" not in text


@pytest.mark.parametrize("demand", list(DemandType))
def test_murree_road_runs_every_preset(isolated: Settings, demand: DemandType) -> None:
    scenario = ScenarioSpec("m", "murree_road", demand, 600, 2026, coordination_enabled=True)
    runner = run(isolated, scenario, ControlMode.ADAPTIVE)
    assert runner.collector.final is not None
    assert runner.collector.final.vehicles_completed > 100
    log = (isolated.runs_dir / "logs" / "ADAPTIVE" / "sumo.log").read_text(encoding="utf-8")
    assert "Error" not in log and "Teleporting" not in log


def test_network_state_from_sumo(isolated: Settings) -> None:
    network = load_network(isolated.networks_dir, "synchro_town")
    scenario = ScenarioSpec("ns", "synchro_town", DemandType.RUSH_HOUR, 400, 2026)
    adapter = SumoTraciAdapter(isolated)
    routes = DemandGenerator(isolated).generate_routes(scenario)
    adapter.start(SimulationConfig(network, (routes,), seed=2026, end_time_sec=400))
    try:
        peak: dict[str, float] = {}
        platoons = 0
        for _ in range(300):
            adapter.step()
            state = adapter.read_network_state()
            platoons += len(state.platoons)
            for link, occupancy in state.link_occupancy.items():
                peak[link] = max(peak.get(link, 0.0), occupancy)
    finally:
        adapter.close()
    assert set(peak) == {link.id for link in network.links}
    assert all(0.0 <= v <= 2.0 for v in peak.values())
    assert max(peak.values()) > 0.1 and platoons > 0
