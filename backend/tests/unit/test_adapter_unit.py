"""SumoTraciAdapter error handling with a stand-in ``traci`` module (no SUMO process needed)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
import traci.constants as tc
from traci.exceptions import FatalTraCIError, TraCIException

import synchro.sim.sumo_traci_adapter as adapter_module
from synchro.config import Settings
from synchro.domain.value_objects import LaneState
from synchro.errors import SumoStartError, TraciConnectionError
from synchro.ids import EdgeId, LaneId
from synchro.sim.sumo_traci_adapter import SumoSession, SumoTraciAdapter
from synchro.sim.traffic_simulator import SimulationConfig
from tests.fakes.fake_simulator import FakeSimulator, make_network


def connection() -> MagicMock:
    conn = MagicMock(name="Connection")
    conn.simulation.getTime.return_value = 0.0
    conn.simulation.getSubscriptionResults.return_value = {
        tc.VAR_DEPARTED_VEHICLES_IDS: (),
        tc.VAR_ARRIVED_VEHICLES_IDS: (),
    }
    conn.vehicle.getAllSubscriptionResults.return_value = {}
    conn.inductionloop.getAllSubscriptionResults.return_value = {}
    conn.lanearea.getAllSubscriptionResults.return_value = {}
    return conn


class FakeTraci:
    """Records start/connect attempts; fails the first ``fail_starts`` starts."""

    def __init__(self, fail_starts: int = 0, connect_ok: bool = True) -> None:
        self.fail_starts = fail_starts
        self.connect_ok = connect_ok
        self.start_ports: list[int | None] = []
        self.conn = connection()
        self.connects = 0

    def start(self, cmd: list[str], port: int | None, numRetries: int, label: str) -> None:
        self.start_ports.append(port)
        if len(self.start_ports) <= self.fail_starts:
            raise FatalTraCIError("connection refused")

    def getConnection(self, label: str) -> MagicMock:
        return self.conn

    def connect(self, **kw: Any) -> MagicMock:
        self.connects += 1
        if not self.connect_ok:
            raise ConnectionRefusedError("SUMO is gone")
        self.conn = connection()
        return self.conn

    def switch(self, label: str) -> None:
        raise TraCIException("not known")

    def close(self, wait: bool = True) -> None:
        pass


@pytest.fixture
def fake_sumo_home(tmp_path: Path) -> Settings:
    home = tmp_path / "Program Files (x86)" / "SUMO"
    (home / "bin").mkdir(parents=True)
    exe = "sumo.exe" if os.name == "nt" else "sumo"
    (home / "bin" / exe).write_bytes(b"")
    return Settings(_env_file=None, sumo_home=home)


def cfg() -> SimulationConfig:
    return SimulationConfig(make_network(), (Path("r.rou.xml"),), seed=1, end_time_sec=10)


def test_start_retries_once_on_a_free_port(
    monkeypatch: pytest.MonkeyPatch, fake_sumo_home: Settings
) -> None:
    fake = FakeTraci(fail_starts=1)
    monkeypatch.setattr(adapter_module, "traci", fake)
    adapter = SumoTraciAdapter(fake_sumo_home)
    adapter.start(cfg())
    assert fake.start_ports == [8813, None]
    fake.conn.trafficlight.setPhase.assert_called_once_with("C", 0)


def test_start_gives_up_after_one_retry(
    monkeypatch: pytest.MonkeyPatch, fake_sumo_home: Settings
) -> None:
    fake = FakeTraci(fail_starts=5)
    monkeypatch.setattr(adapter_module, "traci", fake)
    with pytest.raises(SumoStartError) as info:
        SumoTraciAdapter(fake_sumo_home).start(cfg())
    assert len(fake.start_ports) == 2
    assert isinstance(info.value.__cause__, FatalTraCIError)  # raise ... from e


def test_step_reconnects_once_then_fails(
    monkeypatch: pytest.MonkeyPatch, fake_sumo_home: Settings
) -> None:
    fake = FakeTraci()
    monkeypatch.setattr(adapter_module, "traci", fake)
    adapter = SumoTraciAdapter(fake_sumo_home)
    adapter.start(cfg())

    fake.conn.simulationStep.side_effect = FatalTraCIError("socket closed")
    report = adapter.step()  # first loss: reconnect succeeds, step continues on the new link
    assert fake.connects == 1
    assert report.time_sec == 0.0

    fake.conn.simulationStep.side_effect = FatalTraCIError("socket closed again")
    with pytest.raises(TraciConnectionError):
        adapter.step()  # only ONE reconnect per run
    assert fake.connects == 1


def test_step_fails_when_reconnect_fails(
    monkeypatch: pytest.MonkeyPatch, fake_sumo_home: Settings
) -> None:
    fake = FakeTraci(connect_ok=False)
    monkeypatch.setattr(adapter_module, "traci", fake)
    adapter = SumoTraciAdapter(fake_sumo_home)
    adapter.start(cfg())
    fake.conn.simulationStep.side_effect = FatalTraCIError("socket closed")
    with pytest.raises(TraciConnectionError, match="reconnect failed"):
        adapter.step()


def test_calls_before_start_raise() -> None:
    adapter = SumoTraciAdapter(Settings(_env_file=None))
    with pytest.raises(TraciConnectionError, match="not running"):
        adapter.step()
    adapter.close()  # closing a never-started adapter is harmless


def test_libsumo_flag_is_honest(fake_sumo_home: Settings) -> None:
    with pytest.raises(SumoStartError, match="libsumo"):
        SumoTraciAdapter(fake_sumo_home, use_libsumo=True).start(cfg())


def test_network_change_calls_reach_traci(
    monkeypatch: pytest.MonkeyPatch, fake_sumo_home: Settings
) -> None:
    fake = FakeTraci()
    monkeypatch.setattr(adapter_module, "traci", fake)
    adapter = SumoTraciAdapter(fake_sumo_home)
    adapter.start(cfg())
    conn = fake.conn

    adapter.close_lane(LaneId("e_0"))
    conn.lane.setDisallowed.assert_called_with("e_0", ["all"])
    adapter.set_edge_speed(EdgeId("e"), 4.0)
    conn.edge.setMaxSpeed.assert_called_with("e", 4.0)
    adapter.set_lane_disallowed(LaneId("e_0"), ("pedestrian",))
    conn.lane.setDisallowed.assert_called_with("e_0", ["pedestrian"])
    adapter.set_lane_speed(LaneId("e_0"), 13.89)
    conn.lane.setMaxSpeed.assert_called_with("e_0", 13.89)

    adapter.add_route("r", (EdgeId("a"), EdgeId("b")))
    conn.route.add.assert_called_with("r", ["a", "b"])
    adapter.add_vehicles("r", 2, "car")
    adapter.add_vehicles("r", 1, "bus")
    ids = [c.args[0] for c in conn.vehicle.add.call_args_list]
    assert len(ids) == len(set(ids)) == 3  # BUG-006: never repeat an id

    conn.lane.getDisallowed.return_value = ("pedestrian",)
    conn.lane.getMaxSpeed.return_value = 8.33
    assert adapter.lane_state(LaneId("e_0")) == LaneState(("pedestrian",), 8.33)
    conn.edge.getLaneNumber.return_value = 2
    assert adapter.edge_lanes(EdgeId("e")) == ("e_0", "e_1")
    conn.simulation.findRoute.return_value.edges = ("a", "m", "b")
    assert adapter.find_route(EdgeId("a"), EdgeId("b")) == ("a", "m", "b")


def test_sumo_session_closes_on_error() -> None:
    sim = FakeSimulator()
    with pytest.raises(ValueError, match="boom"), SumoSession(sim, cfg()):
        raise ValueError("boom")
    assert sim.started and sim.closed


def test_sumo_session_closes_when_start_fails() -> None:
    class BrokenStart(FakeSimulator):
        def start(self, cfg: SimulationConfig) -> None:
            raise SumoStartError("no SUMO")

    sim = BrokenStart()
    with pytest.raises(SumoStartError), SumoSession(sim, cfg()):
        pass
    assert sim.closed
