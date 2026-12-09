"""A scriptable in-memory traffic simulator for unit tests.

``FakeSimulator`` does NOT inherit from ``TrafficSimulator``; it satisfies the Protocol only by having
the same methods (structural typing). It runs a tiny deterministic queue model: every approach gains
vehicles at a fixed rate, and while its phase is green it discharges at a saturation rate. A test can
also replace the model with a script: ``queue_script(tls_id, t) -> {approach: queue}``.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from synchro.control.live_accidents import CrashCandidate
from synchro.domain.network_spec import (
    ApproachSpec,
    DemandRole,
    JunctionSpec,
    NetworkSpec,
    PhaseSpec,
)
from synchro.domain.value_objects import (
    CompletedTrip,
    JunctionState,
    LaneState,
    NetworkState,
    SignalAhead,
)
from synchro.ids import EdgeId, LaneId, TlsId, VehicleId
from synchro.sim.traffic_simulator import SimulationConfig, StepReport, VehicleFrame

QueueScript = Callable[[TlsId, float], Mapping[str, int]]
OPEN_LANE = LaneState(("pedestrian",), 13.89)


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
    # pedestrians: arrival times (s) per junction; they all cross as soon as WALK is green
    ped_arrivals: Mapping[TlsId, Sequence[float]] = field(default_factory=dict)
    ped_waits_served: list[float] = field(default_factory=list)
    _peds_waiting: dict[TlsId, list[float]] = field(default_factory=dict)
    _peds_pending: dict[TlsId, list[float]] = field(default_factory=dict)

    network_script: Callable[[float], NetworkState] | None = None
    signal_script: Callable[[VehicleId, float], SignalAhead | None] | None = None
    started: bool = False
    closed: bool = False
    now: float = 0.0
    set_phase_calls: list[tuple[float, TlsId, int]] = field(default_factory=list)
    closed_lanes: list[LaneId] = field(default_factory=list)
    lanes_per_edge: int = 2
    lanes: dict[LaneId, LaneState] = field(default_factory=dict)
    routes: dict[str, tuple[EdgeId, ...]] = field(default_factory=dict)
    rerouted_around: list[EdgeId] = field(default_factory=list)
    added: list[tuple[float, str, str]] = field(default_factory=list)  # (time, route, vtype)
    stopped: dict[VehicleId, tuple[str, int, float]] = field(default_factory=dict)
    raining: bool = False
    arrived: bool = False
    parked_beside: list[tuple[str, str, float]] = field(default_factory=list)
    sent_home: list[tuple[str, str]] = field(default_factory=list)
    types: frozenset[str] = frozenset({"car", "ambulance", "breakdown", "wreck", "works"})
    zones: dict[str, tuple[str, float, float]] = field(default_factory=dict)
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
            self._peds_waiting[j.tls_id] = []
            self._peds_pending[j.tls_id] = sorted(self.ped_arrivals.get(j.tls_id, ()))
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
        for tls, pending in self._peds_pending.items():
            while pending and pending[0] <= self.now:
                self._peds_waiting[tls].append(pending.pop(0))
            self._cross_if_walking(tls)
        return StepReport(self.now, tuple(completed), departed=0, running=0)

    def _walk_is_green(self, tls_id: TlsId) -> bool:
        junction = self._junctions[tls_id]
        walk = junction.walk_phase
        return walk is not None and self._sumo_phase[tls_id] == junction.phases[walk].green_index

    def _cross_if_walking(self, tls_id: TlsId) -> None:
        if tls_id in self._peds_waiting and self._walk_is_green(tls_id):
            self.ped_waits_served += [self.now - a for a in self._peds_waiting[tls_id]]
            self._peds_waiting[tls_id] = []

    def longest_ped_wait(self) -> float:
        """Longest wait of any pedestrian, served or still waiting."""
        waiting = [self.now - a for peds in self._peds_waiting.values() for a in peds]
        return max([*self.ped_waits_served, *waiting], default=0.0)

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
        waits = {aid: float(q) * 2.0 for aid, q in queues.items()}
        peds = self._peds_waiting.get(tls_id, [])
        walk_wait = max((self.now - a for a in peds), default=0.0)
        if tls_id in self.ped_arrivals:
            queues["P"] = len(peds)
            waits["P"] = walk_wait
        return JunctionState(
            tls_id=tls_id,
            queues=queues,
            waits=waits,
            arrivals=arrivals,
            current_phase=self._phase[tls_id],
            elapsed_green_sec=self.now - self._green_since[tls_id],
            phase_count=self._junctions[tls_id].phase_count,
            walk_phase=self._junctions[tls_id].walk_phase,
            walk_wait_sec=walk_wait,
        )

    def read_network_state(self) -> NetworkState:
        if self.network_script is not None:
            return self.network_script(self.now)
        return NetworkState(time_sec=self.now)

    def set_phase(self, tls_id: TlsId, index: int) -> None:
        junction = self._junctions[tls_id]
        logical = junction.phase_of_sumo_index(index)
        self.set_phase_calls.append((self.now, tls_id, index))
        self._sumo_phase[tls_id] = index
        self._phase[tls_id] = logical
        if index == junction.phases[logical].green_index:
            self._green_since[tls_id] = self.now
            self._cross_if_walking(tls_id)

    def close_lane(self, lane_id: LaneId) -> None:
        self.closed_lanes.append(lane_id)
        # like SUMO, a closed lane forbids every class, "passenger" and "pedestrian" included
        self.set_lane_disallowed(lane_id, ("all", "passenger", "pedestrian"))

    def set_edge_speed(self, edge_id: EdgeId, v: float) -> None:
        for lane in self.edge_lanes(edge_id):
            self.set_lane_speed(lane, v)

    def edge_lanes(self, edge_id: EdgeId) -> tuple[LaneId, ...]:
        return tuple(LaneId(f"{edge_id}_{i}") for i in range(self.lanes_per_edge))

    def lane_state(self, lane_id: LaneId) -> LaneState:
        return self.lanes.get(lane_id, OPEN_LANE)

    def set_lane_disallowed(self, lane_id: LaneId, classes: Sequence[str]) -> None:
        self.lanes[lane_id] = LaneState(tuple(classes), self.lane_state(lane_id).max_speed)

    def set_lane_speed(self, lane_id: LaneId, v: float) -> None:
        self.lanes[lane_id] = LaneState(self.lane_state(lane_id).disallowed, v)

    def reroute_around(self, edge_id: EdgeId, share: float = 1.0, key: str = "") -> int:
        self.rerouted_around.append(edge_id)
        return 0

    def find_route(self, from_edge: EdgeId, to_edge: EdgeId) -> tuple[EdgeId, ...]:
        # like SUMO: you cannot drive INTO a network entrance, nor onwards from an exit
        if from_edge == to_edge:
            return (from_edge,)
        if to_edge.endswith("_in") or from_edge.endswith("_out"):
            return ()
        return (from_edge, to_edge)

    def vehicle_types(self) -> frozenset[str]:
        return self.types

    def add_route(self, route_id: str, edges: Sequence[EdgeId]) -> None:
        if route_id in self.routes:
            raise ValueError(f"route {route_id} already exists")
        self.routes[route_id] = tuple(edges)

    def add_vehicles(self, route_id: str, n: int, vtype: str) -> tuple[VehicleId, ...]:
        if route_id not in self.routes:
            raise ValueError(f"unknown route {route_id}")
        ids = tuple(VehicleId(f"{route_id}.added.{len(self.added) + k}") for k in range(n))
        self.added += [(self.now, route_id, vtype)] * n
        return ids

    def lane_length(self, lane_id: LaneId) -> float:
        return 100.0

    def add_stopped_vehicle(
        self, route_id: str, vtype: str, lane_index: int, position: float
    ) -> VehicleId:
        vehicle = VehicleId(f"{route_id}.stopped.{len(self.stopped)}.{position:.1f}")
        self.stopped[vehicle] = (vtype, lane_index, position)
        return vehicle

    def remove_vehicle(self, vehicle_id: VehicleId) -> None:
        del self.stopped[vehicle_id]

    def set_rain(self, raining: bool) -> None:
        self.raining = raining

    def route_length(self, from_edge: EdgeId, to_edge: EdgeId) -> float | None:
        return 100.0 * (1 + abs(hash((from_edge, to_edge))) % 7)

    def lane_position(self, vehicle_id: VehicleId) -> float:
        return 50.0

    def vehicle_stopped(self, vehicle_id: VehicleId) -> bool:
        return self.arrived

    def vehicle_progress(self, vehicle_id: VehicleId) -> tuple[str, float, float] | None:
        return ("eb_j3_e", 90.0, 0.0) if self.arrived else ("eb_j3_e", 10.0, 9.0)

    def vehicle_present(self, vehicle_id: VehicleId) -> bool:
        return True

    def stop_beside(
        self, vehicle_id: VehicleId, edge_id: EdgeId, position: float, lane_index: int
    ) -> None:
        self.parked_beside.append((vehicle_id, edge_id, position))

    def send_home(self, vehicle_id: VehicleId, exit_edge: EdgeId) -> None:
        self.sent_home.append((vehicle_id, exit_edge))

    def crash_candidates(self) -> tuple[CrashCandidate, ...]:
        return ()

    def crash(self, follower: VehicleId, leader: VehicleId, leader_stalled: bool) -> None:
        pass

    def tow(self, vehicle_id: VehicleId) -> None:
        pass

    def set_slow_zone(self, key: str, edge_id: EdgeId, radius_m: float, factor: float) -> None:
        self.zones[key] = (edge_id, radius_m, factor)

    def clear_slow_zone(self, key: str) -> None:
        self.zones.pop(key, None)

    def vehicle_signal_ahead(self, vehicle_id: VehicleId) -> SignalAhead | None:
        if self.signal_script is None:
            return None
        return self.signal_script(vehicle_id, self.now)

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
    # one signal link per arm, in the same order, so link_index -> arm is easy to script
    return JunctionSpec(
        TlsId(tls_id),
        f"Junction {tls_id}",
        specs,
        tuple(ApproachSpec(a, "pedestrian" if a == "P" else "vehicle") for a in ids),
        signal_links=tuple(ids),
    )


def make_network(*junctions: JunctionSpec) -> NetworkSpec:
    """A NetworkSpec around fake junctions (paths are never opened by the fake).

    Every vehicle approach "X" of a junction is fed by road edge "x_in"; "x_out" leaves it. The
    western and eastern arms are the main road.
    """
    from pathlib import Path

    folder = Path("fake")
    junctions = tuple(
        dataclasses.replace(
            j,
            approaches=tuple(
                (
                    dataclasses.replace(a, upstream_edges=(EdgeId(f"{a.id.lower()}_in"),))
                    if a.kind == "vehicle" and not a.upstream_edges
                    else a
                )
                for a in j.approaches
            ),
        )
        for j in (junctions or (make_junction(),))
    )
    arms = ("e", "n", "s", "w")
    role = {"w": "main_eb", "e": "main_wb", "n": "side", "s": "side"}
    sink_role = {"w": "main_w", "e": "main_e", "n": "side", "s": "side"}
    return NetworkSpec(
        name="fake",
        title="fake network",
        folder=folder,
        net_file=folder / "fake.net.xml",
        sumocfg=folder / "fake.sumocfg",
        vtypes_file=folder / "vtypes.add.xml",
        additional_files=(),
        junctions=junctions,
        origins=tuple(DemandRole(EdgeId(f"{a}_in"), role[a], a.upper()) for a in arms),
        sinks=tuple(DemandRole(EdgeId(f"{a}_out"), sink_role[a], a.upper()) for a in arms),
        wagon_stops=(),
        school_walk=None,
        road_edges=frozenset(EdgeId(f"{a}_{d}") for a in arms for d in ("in", "out")),
    )
