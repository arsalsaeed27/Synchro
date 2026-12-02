"""A scriptable in-memory traffic simulator for unit tests.

``FakeSimulator`` does NOT inherit from ``TrafficSimulator``; it satisfies the Protocol only by having
the same methods (structural typing). It runs a tiny deterministic queue model: every approach gains
vehicles at a fixed rate, and while its phase is green it discharges at a saturation rate. A test can
also replace the model with a script: ``queue_script(tls_id, t) -> {approach: queue}``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from synchro.domain.network_spec import (
    ApproachSpec,
    JunctionSpec,
    NetworkSpec,
    PhaseSpec,
)
from synchro.domain.value_objects import CompletedTrip, JunctionState
from synchro.ids import EdgeId, LaneId, TlsId, VehicleId
from synchro.sim.traffic_simulator import SimulationConfig, StepReport, VehicleFrame

QueueScript = Callable[[TlsId, float], Mapping[str, int]]


@dataclass
class _Approach:
    rate: float  # vehicles per second
    queue: float = 0.0
    arrived_since_read: float = 0.0
    served_total: float = 0.0  # fractional discharge accumulates ...
    completed: int = 0  # ... and becomes whole completed vehicles


@dataclass
class FakeSimulator:
    """Deterministic stand-in for SumoTraciAdapter."""

    rates: Mapping[TlsId, Mapping[str, float]] = field(default_factory=dict)
    saturation_per_sec: float = 0.5
    queue_script: QueueScript | None = None
    fail_on_step: int | None = None  # raise RuntimeError at this step (tests SumoSession cleanup)

    started: bool = False
    closed: bool = False
    now: float = 0.0
    set_phase_calls: list[tuple[float, TlsId, int]] = field(default_factory=list)
    closed_lanes: list[LaneId] = field(default_factory=list)
    _junctions: dict[TlsId, JunctionSpec] = field(default_factory=dict)
    _state: dict[TlsId, dict[str, _Approach]] = field(default_factory=dict)
    _sumo_phase: dict[TlsId, int] = field(default_factory=dict)
    _phase: dict[TlsId, int] = field(default_factory=dict)
    _green_since: dict[TlsId, float] = field(default_factory=dict)
    _trips: int = 0

    def start(self, cfg: SimulationConfig) -> None:
        self.started = True
        self._junctions = {j.tls_id: j for j in cfg.network.junctions}
        for j in cfg.network.junctions:
            rates = self.rates.get(j.tls_id, {})
            self._state[j.tls_id] = {a.id: _Approach(rates.get(a.id, 0.0)) for a in j.approaches}
            self.set_phase(j.tls_id, j.phases[0].green_index)

    def step(self) -> StepReport:
        if self.fail_on_step is not None and self.now + 1 >= self.fail_on_step:
            raise RuntimeError("simulated crash")
        self.now += 1.0
        completed = []
        for tls, approaches in self._state.items():
            junction = self._junctions[tls]
            phase = junction.phases[self._phase[tls]]
            green = self._sumo_phase[tls] == phase.green_index
            for aid, a in approaches.items():
                a.queue += a.rate
                a.arrived_since_read += a.rate
                if green and aid in phase.approaches:
                    served = min(a.queue, self.saturation_per_sec)
                    a.queue -= served
                    a.served_total += served
                    while a.completed < int(a.served_total):
                        a.completed += 1
                        self._trips += 1
                        completed.append(
                            CompletedTrip(
                                VehicleId(f"v{self._trips}"),
                                depart_sec=max(0.0, self.now - 60),
                                arrival_sec=self.now,
                                waiting_sec=a.queue,
                            )
                        )
        return StepReport(self.now, tuple(completed), departed=0, running=0)

    def read_junction_state(self, tls_id: TlsId) -> JunctionState:
        approaches = self._state[tls_id]
        if self.queue_script is not None:
            queues = dict(self.queue_script(tls_id, self.now))
        else:
            queues = {aid: int(a.queue) for aid, a in approaches.items()}
        arrivals = {}
        for aid, a in approaches.items():
            arrivals[aid] = int(a.arrived_since_read)
            a.arrived_since_read -= arrivals[aid]
        return JunctionState(
            tls_id=tls_id,
            queues=queues,
            waits={aid: float(q) * 2.0 for aid, q in queues.items()},
            arrivals=arrivals,
            current_phase=self._phase[tls_id],
            elapsed_green_sec=self.now - self._green_since[tls_id],
            phase_count=self._junctions[tls_id].phase_count,
        )

    def set_phase(self, tls_id: TlsId, index: int) -> None:
        junction = self._junctions[tls_id]
        logical = junction.phase_of_sumo_index(index)
        self.set_phase_calls.append((self.now, tls_id, index))
        self._sumo_phase[tls_id] = index
        self._phase[tls_id] = logical
        if index == junction.phases[logical].green_index:
            self._green_since[tls_id] = self.now

    def close_lane(self, lane_id: LaneId) -> None:
        self.closed_lanes.append(lane_id)

    def set_edge_speed(self, edge_id: EdgeId, v: float) -> None:
        del edge_id, v

    def add_vehicles(self, route_id: str, n: int, vtype: str) -> None:
        del route_id, n, vtype

    def vehicle_frames(self) -> tuple[VehicleFrame, ...]:
        return ()

    def close(self) -> None:
        self.closed = True

    # --------------------------------------------------------------------------- test helpers
    def green_intervals(self, tls_id: TlsId) -> list[tuple[int, float, float]]:
        """(logical phase, green start, green end) for every completed green of a junction."""
        junction = self._junctions[tls_id]
        calls = [(t, i) for t, tls, i in self.set_phase_calls if tls == tls_id]
        out = []
        for (t0, i0), (t1, _) in zip(calls, calls[1:], strict=False):
            logical = junction.phase_of_sumo_index(i0)
            if i0 == junction.phases[logical].green_index:
                out.append((logical, t0, t1))
        return out


def make_junction(
    tls_id: str = "C",
    phases: Sequence[tuple[str, tuple[str, ...], int]] = (
        ("E–W", ("E", "W"), 40),
        ("N–S", ("N", "S"), 40),
    ),
) -> JunctionSpec:
    """A junction with SUMO program [G0, Y0, AR0, G1, Y1, AR1, ...] like the built networks."""
    specs = tuple(
        PhaseSpec(name, 3 * k, 3 * k + 1, 3 * k + 2, approaches, green)
        for k, (name, approaches, green) in enumerate(phases)
    )
    ids = sorted({a for _, approaches, _ in phases for a in approaches})
    return JunctionSpec(
        TlsId(tls_id),
        f"Junction {tls_id}",
        specs,
        tuple(ApproachSpec(a, "pedestrian" if a == "P" else "vehicle") for a in ids),
    )


def make_network(*junctions: JunctionSpec) -> NetworkSpec:
    """A NetworkSpec around fake junctions (paths are never opened by the fake)."""
    from pathlib import Path

    folder = Path("fake")
    return NetworkSpec(
        name="fake",
        title="fake network",
        folder=folder,
        net_file=folder / "fake.net.xml",
        sumocfg=folder / "fake.sumocfg",
        vtypes_file=folder / "vtypes.add.xml",
        additional_files=(),
        junctions=junctions or (make_junction(),),
        origins=(),
        sinks=(),
        wagon_stops=(),
        school_walk=None,
    )
