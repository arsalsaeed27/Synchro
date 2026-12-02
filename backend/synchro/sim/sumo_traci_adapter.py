"""Eclipse SUMO through TraCI. This is the ONLY module in SYNCHRO that imports ``traci``.

Detector readings are fetched with TraCI subscriptions (one batched reply per step instead of one
call per detector). Signals are driven phase by phase: every ``set_phase`` also sets a very long
phase duration, so SUMO never advances a signal on its own while the runner is in control.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from functools import partial
from itertools import count
from types import TracebackType
from typing import Any, Final, TypeVar

import traci
import traci.constants as tc
from traci.exceptions import FatalTraCIError, TraCIException

from synchro.config import Settings
from synchro.domain.network_spec import ApproachSpec, JunctionSpec
from synchro.domain.value_objects import (
    CompletedTrip,
    JunctionState,
    LaneState,
    NetworkState,
    Platoon,
    SignalAhead,
)
from synchro.errors import SumoStartError, TraciConnectionError
from synchro.ids import EdgeId, LaneId, TlsId, VehicleId
from synchro.sim.platoons import detect_platoon
from synchro.sim.traffic_simulator import (
    SimulationConfig,
    StepReport,
    TrafficSimulator,
    VehicleFrame,
)

log = logging.getLogger(__name__)

HOLD_PHASE_SEC: Final = 1_000_000.0  # "forever": the runner decides when a phase ends
CONNECT_RETRIES: Final = 10
BRAKING_DECEL: Final = -0.5  # m/s² below which a vehicle shows brake lights
STOPPED_SPEED: Final = 0.1  # m/s
_CONNECTION_ERRORS: Final = (FatalTraCIError, TraCIException, ConnectionError, OSError)

T = TypeVar("T")


class SumoTraciAdapter:
    """TrafficSimulator implementation backed by a SUMO process controlled over TraCI."""

    def __init__(self, settings: Settings, *, use_libsumo: bool = False) -> None:
        self._settings = settings
        # SC: types of variables — instance variables, one copy per adapter object.
        self.use_libsumo = use_libsumo
        self.port: int | None = None
        self._conn: Any = None
        self._label = f"synchro-{id(self)}"
        self._cfg: SimulationConfig | None = None
        self._junctions: dict[TlsId, JunctionSpec] = {}
        self._now = 0.0
        self._phase: dict[TlsId, int] = {}  # logical phase currently shown (or being cleared)
        self._green_since: dict[TlsId, float] = {}
        self._depart: dict[str, float] = {}
        self._wait: dict[str, float] = {}
        self._acc_wait: dict[str, float] = {}
        self._e1_owner: dict[str, tuple[TlsId, str]] = {}
        self._e1_prev: dict[str, frozenset[str]] = {}
        self._arrivals: dict[tuple[TlsId, str], int] = {}
        self._e2: dict[str, dict[int, Any]] = {}
        self._reconnects = 0
        self._added = count()  # unique ids for vehicles inserted over TraCI
        self._reroute_tried: set[tuple[str, EdgeId]] = set()
        self._link_edges: dict[str, int] = {}  # edge id -> subscribed (shared between links)
        self._edge_vehicles: dict[str, dict[int, Any]] = {}
        self._motion: dict[str, tuple[float, float]] = {}  # vehicle -> (lane position, speed)

    # ------------------------------------------------------------------------------ lifecycle
    def start(self, cfg: SimulationConfig) -> None:
        """Launch SUMO (or sumo-gui) and take control of every signal in the network."""
        if self.use_libsumo:
            raise SumoStartError("use_libsumo=True needs the 'libsumo' package, not installed")
        self._cfg = cfg
        self._junctions = {j.tls_id: j for j in cfg.network.junctions}
        cmd = self._command(cfg)
        preferred = self._settings.traci_base_port + cfg.worker_index
        try:
            self._launch(cmd, preferred)
        except _CONNECTION_ERRORS as first:
            # SC: exception handling — one retry on a free port, then a specific SynchroError.
            log.warning(
                "TraCI start on port %s failed (%s); retrying on a free port",
                preferred,
                first,
            )
            self._discard_connection()
            try:
                self._launch(cmd, None)
            except _CONNECTION_ERRORS as second:
                self._discard_connection()
                raise SumoStartError(
                    f"SUMO did not start ({second}); see the SUMO log in {cfg.log_dir}"
                ) from second
        self._now = float(self._conn.simulation.getTime())
        self._subscribe_all()
        for j in cfg.network.junctions:
            self.set_phase(j.tls_id, j.phases[0].green_index)

    def _command(self, cfg: SimulationConfig) -> list[str]:
        binary = self._settings.sumo_binary("sumo-gui" if cfg.gui else "sumo")
        cmd = [
            str(binary),
            "--configuration-file", str(cfg.network.sumocfg),
            "--route-files", ",".join(str(p) for p in cfg.route_files),
            "--seed", str(cfg.seed),
            "--end", str(cfg.end_time_sec),
            "--no-step-log", "true",
            "--duration-log.disable", "true",
            # A road-blockage incident closes edges that planned routes use. Without this SUMO
            # quits the whole run ("has no valid route"); with it, vehicles queue (BUG-007).
            "--ignore-route-errors", "true",
        ]  # fmt: skip
        if cfg.log_dir is not None:
            cfg.log_dir.mkdir(parents=True, exist_ok=True)
            cmd += ["--log", str(cfg.log_dir / "sumo.log")]
        if cfg.gui:
            cmd += ["--start", "true", "--quit-on-end", "true", "--delay", "100"]
        return cmd

    def _launch(self, cmd: list[str], port: int | None) -> None:
        traci.start(cmd, port=port, numRetries=CONNECT_RETRIES, label=self._label)
        self._conn = traci.getConnection(self._label)
        self.port = port
        log.info("SUMO started (%s, TraCI port %s)", cmd[0], port or "auto")

    def _subscribe_all(self) -> None:
        c = self._conn
        c.simulation.subscribe([tc.VAR_DEPARTED_VEHICLES_IDS, tc.VAR_ARRIVED_VEHICLES_IDS])
        for j in self._junctions.values():
            for a in j.approaches:
                for det in a.e1_detectors:
                    self._e1_owner[det] = (j.tls_id, a.id)
                    c.inductionloop.subscribe(det, [tc.LAST_STEP_VEHICLE_ID_LIST])
                for det in a.e2_detectors:
                    c.lanearea.subscribe(
                        det,
                        [
                            tc.LAST_STEP_VEHICLE_HALTING_NUMBER,
                            tc.LAST_STEP_VEHICLE_ID_LIST,
                        ],
                    )
        self._e2 = dict(c.lanearea.getAllSubscriptionResults())
        assert self._cfg is not None
        for link in self._cfg.network.links:
            for edge in link.edges:
                c.edge.subscribe(edge.id, [tc.LAST_STEP_VEHICLE_ID_LIST])
        self._edge_vehicles = dict(c.edge.getAllSubscriptionResults())

    def close(self) -> None:
        """Close TraCI and wait for SUMO to exit; safe to call twice."""
        if self._conn is None:
            return
        try:
            self._conn.close()
        except _CONNECTION_ERRORS as e:
            log.warning("closing TraCI failed (SUMO already gone?): %s", e)
        finally:
            self._discard_connection()

    def _discard_connection(self) -> None:
        self._conn = None
        try:
            traci.switch(self._label)
        except TraCIException:
            return  # label not registered (never connected / already removed)
        try:
            traci.close(wait=False)
        except _CONNECTION_ERRORS:
            return

    # ------------------------------------------------------------------------------ stepping
    def step(self) -> StepReport:
        """Advance one step; on a lost connection try ONE reconnect, else TraciConnectionError."""
        c = self._require_conn()
        try:
            c.simulationStep()
        except FatalTraCIError as e:
            self._reconnect_once(e)
            c = self._require_conn()
            c.simulationStep()
        return self._collect_step()

    def _reconnect_once(self, cause: FatalTraCIError) -> None:
        if self._reconnects >= 1 or self.port is None:
            self._discard_connection()
            raise TraciConnectionError(f"TraCI connection lost: {cause}") from cause
        self._reconnects += 1
        log.warning("TraCI connection lost (%s); reconnecting once to port %s", cause, self.port)
        try:
            self._conn = traci.connect(port=self.port, numRetries=2, label=f"{self._label}-r")
            self._subscribe_all()
        except _CONNECTION_ERRORS as e:
            self._conn = None
            raise TraciConnectionError(f"TraCI connection lost and reconnect failed: {e}") from e

    def _collect_step(self) -> StepReport:
        c = self._conn
        self._now = t = float(c.simulation.getTime())
        sim = c.simulation.getSubscriptionResults()
        for vid in sim[tc.VAR_DEPARTED_VEHICLES_IDS]:
            self._depart[vid] = t
            c.vehicle.subscribe(
                vid,
                [
                    tc.VAR_WAITING_TIME,
                    tc.VAR_ACCUMULATED_WAITING_TIME,
                    tc.VAR_LANEPOSITION,
                    tc.VAR_SPEED,
                ],
            )
        completed = []
        for vid in sim[tc.VAR_ARRIVED_VEHICLES_IDS]:
            completed.append(
                CompletedTrip(
                    VehicleId(vid),
                    depart_sec=self._depart.pop(vid, t),
                    arrival_sec=t,
                    waiting_sec=self._acc_wait.pop(vid, 0.0),
                )
            )
            self._wait.pop(vid, None)
            self._motion.pop(vid, None)
        vehicles = c.vehicle.getAllSubscriptionResults()
        for vid, values in vehicles.items():
            self._wait[vid] = float(values[tc.VAR_WAITING_TIME])
            self._acc_wait[vid] = float(values[tc.VAR_ACCUMULATED_WAITING_TIME])
            self._motion[vid] = (float(values[tc.VAR_LANEPOSITION]), float(values[tc.VAR_SPEED]))
        self._edge_vehicles = dict(c.edge.getAllSubscriptionResults())
        for det, values in c.inductionloop.getAllSubscriptionResults().items():
            ids = frozenset(values[tc.LAST_STEP_VEHICLE_ID_LIST])
            new = len(ids - self._e1_prev.get(det, frozenset()))
            self._e1_prev[det] = ids
            if new:
                key = self._e1_owner[det]
                self._arrivals[key] = self._arrivals.get(key, 0) + new
        self._e2 = dict(c.lanearea.getAllSubscriptionResults())
        return StepReport(
            time_sec=t,
            completed=tuple(completed),
            departed=len(sim[tc.VAR_DEPARTED_VEHICLES_IDS]),
            running=len(vehicles),
        )

    def read_network_state(self) -> NetworkState:
        """Link occupancy and arriving platoons from this step's edge subscriptions."""
        assert self._cfg is not None
        occupancy: dict[str, float] = {}
        platoons: dict[str, Platoon] = {}
        for link in self._cfg.network.links:
            count_on_link = 0
            positions: list[tuple[float, float]] = []
            for edge in link.edges:
                ids = self._edge_vehicles.get(edge.id, {}).get(tc.LAST_STEP_VEHICLE_ID_LIST, ())
                count_on_link += len(ids)
                for vid in ids:
                    motion = self._motion.get(vid)
                    if motion is not None:
                        position, speed = motion
                        positions.append((max(0.0, edge.length - position) + edge.to_stop, speed))
            occupancy[link.id] = count_on_link / link.capacity_veh
            platoon = detect_platoon(positions)
            if platoon is not None:
                platoons[link.id] = platoon
        return NetworkState(occupancy, platoons, self._now)

    # ------------------------------------------------------------------------------- signals
    def read_junction_state(self, tls_id: TlsId) -> JunctionState:
        """Detector readings for one junction (from this step's subscription results)."""
        junction = self._junctions[tls_id]
        queues: dict[str, int] = {}
        waits: dict[str, float] = {}
        arrivals: dict[str, int] = {}
        walk_wait = 0.0
        for a in junction.approaches:
            if a.kind == "vehicle":
                queues[a.id], waits[a.id] = self._vehicle_queue(a)
            else:
                queues[a.id], waits[a.id], longest = self._guarded(
                    partial(self._pedestrian_queue, a)
                )
                walk_wait = max(walk_wait, longest)
            arrivals[a.id] = self._arrivals.pop((tls_id, a.id), 0)
        # SC: primitive vs reference types — queues/waits/arrivals are fresh dicts built here and
        # JunctionState copies them again, so the controller can never mutate adapter state.
        return JunctionState(
            tls_id=tls_id,
            queues=queues,
            waits=waits,
            arrivals=arrivals,
            current_phase=self._phase[tls_id],
            elapsed_green_sec=max(0.0, self._now - self._green_since[tls_id]),
            phase_count=junction.phase_count,
            walk_phase=junction.walk_phase,
            walk_wait_sec=walk_wait,
        )

    def _vehicle_queue(self, approach: ApproachSpec) -> tuple[int, float]:
        halting = 0
        vehicles: set[str] = set()
        for det in approach.e2_detectors:
            values = self._e2.get(det)
            if values is None:
                continue
            halting += int(values[tc.LAST_STEP_VEHICLE_HALTING_NUMBER])
            vehicles.update(values[tc.LAST_STEP_VEHICLE_ID_LIST])
        if not vehicles:
            return halting, 0.0
        return halting, sum(self._wait.get(v, 0.0) for v in vehicles) / len(vehicles)

    def _pedestrian_queue(self, approach: ApproachSpec) -> tuple[int, float, float]:
        """(waiting pedestrians, their mean wait, their longest wait)."""
        c = self._conn
        waits = [
            float(c.person.getWaitingTime(p))
            for wa in approach.walkingareas
            for p in c.edge.getLastStepPersonIDs(wa)
            if c.person.getNextEdge(p) in approach.crossings
        ]
        mean = sum(waits) / len(waits) if waits else 0.0
        return len(waits), mean, max(waits, default=0.0)

    def set_phase(self, tls_id: TlsId, index: int) -> None:
        """Show SUMO phase ``index`` and hold it; a green index restarts the green timer."""
        junction = self._junctions[tls_id]
        logical = junction.phase_of_sumo_index(index)

        def apply() -> None:
            self._conn.trafficlight.setPhase(tls_id, index)
            self._conn.trafficlight.setPhaseDuration(tls_id, HOLD_PHASE_SEC)

        self._guarded(apply)
        self._phase[tls_id] = logical
        if index == junction.phases[logical].green_index:
            self._green_since[tls_id] = self._now

    # ----------------------------------------------------------------------------- incidents
    def close_lane(self, lane_id: LaneId) -> None:
        """Forbid every vehicle class on the lane."""
        self._guarded(lambda: self._conn.lane.setDisallowed(lane_id, ["all"]))

    def set_edge_speed(self, edge_id: EdgeId, v: float) -> None:
        """Set the edge's speed limit (m/s)."""
        self._guarded(lambda: self._conn.edge.setMaxSpeed(edge_id, v))

    def edge_lanes(self, edge_id: EdgeId) -> tuple[LaneId, ...]:
        """Lane ids of an edge, kerb lane first."""
        count = self._guarded(lambda: int(self._conn.edge.getLaneNumber(edge_id)))
        return tuple(LaneId(f"{edge_id}_{i}") for i in range(count))

    def lane_state(self, lane_id: LaneId) -> LaneState:
        """Permissions and speed limit as SUMO reports them."""
        return self._guarded(
            lambda: LaneState(
                tuple(self._conn.lane.getDisallowed(lane_id)),
                float(self._conn.lane.getMaxSpeed(lane_id)),
            )
        )

    def set_lane_disallowed(self, lane_id: LaneId, classes: Sequence[str]) -> None:
        """Forbid exactly ``classes`` on the lane."""
        self._guarded(lambda: self._conn.lane.setDisallowed(lane_id, list(classes)))

    def set_lane_speed(self, lane_id: LaneId, v: float) -> None:
        """Set one lane's speed limit (m/s)."""
        self._guarded(lambda: self._conn.lane.setMaxSpeed(lane_id, v))

    def reroute_around(self, edge_id: EdgeId) -> int:
        """Give vehicles still heading for ``edge_id`` a new route if SUMO can find one.

        Each vehicle is tried once per edge; those without an alternative keep their route and wait.
        Returns the number of vehicles whose route changed.
        """

        def reroute() -> int:
            v = self._conn.vehicle
            changed = 0
            for vid in v.getIDList():
                if (vid, edge_id) in self._reroute_tried:
                    continue
                route = tuple(v.getRoute(vid))
                if edge_id not in route[max(0, v.getRouteIndex(vid)) + 1 :]:
                    continue
                self._reroute_tried.add((vid, edge_id))
                v.rerouteTraveltime(vid)
                changed += tuple(v.getRoute(vid)) != route
            return changed

        return self._guarded(reroute)

    def find_route(self, from_edge: EdgeId, to_edge: EdgeId) -> tuple[EdgeId, ...]:
        """SUMO's fastest route between two edges, or () when there is none."""
        stage = self._guarded(lambda: self._conn.simulation.findRoute(from_edge, to_edge))
        return tuple(EdgeId(e) for e in stage.edges)

    def add_route(self, route_id: str, edges: Sequence[EdgeId]) -> None:
        """Register a route under ``route_id``."""
        self._guarded(lambda: self._conn.route.add(route_id, list(edges)))

    def add_vehicles(self, route_id: str, n: int, vtype: str) -> tuple[VehicleId, ...]:
        """Insert ``n`` vehicles on an existing route, departing now; returns their ids."""

        def add() -> tuple[VehicleId, ...]:
            ids = []
            for _ in range(n):
                # a run-wide counter: SUMO aborts the whole simulation on a repeated vehicle id
                vid = f"{route_id}.added.{next(self._added)}"
                self._conn.vehicle.add(
                    vid, route_id, typeID=vtype, depart="now", departLane="best", departSpeed="max"
                )
                ids.append(VehicleId(vid))
            return tuple(ids)

        return self._guarded(add)

    def vehicle_signal_ahead(self, vehicle_id: VehicleId) -> SignalAhead | None:
        """Next signal and the distance to its stop line."""

        def ahead() -> SignalAhead | None:
            if vehicle_id not in self._conn.vehicle.getIDList():
                return None
            upcoming = self._conn.vehicle.getNextTLS(vehicle_id)
            if not upcoming:
                return None
            tls_id, link_index, distance, _state = upcoming[0]
            return SignalAhead(TlsId(tls_id), int(link_index), float(distance))

        return self._guarded(ahead)

    def vehicle_frames(self) -> tuple[VehicleFrame, ...]:
        """Position, heading, type, speed and braking flag of every vehicle."""

        def frames() -> tuple[VehicleFrame, ...]:
            v = self._conn.vehicle
            out = []
            for vid in v.getIDList():
                x, y = v.getPosition(vid)
                speed = float(v.getSpeed(vid))
                braking = speed < STOPPED_SPEED or float(v.getAcceleration(vid)) < BRAKING_DECEL
                out.append(
                    VehicleFrame(
                        VehicleId(vid), float(x), float(y), float(v.getAngle(vid)),
                        str(v.getTypeID(vid)), speed, braking,
                    )  # fmt: skip
                )
            return tuple(out)

        return self._guarded(frames)

    # -------------------------------------------------------------------------------- helpers
    def _require_conn(self) -> Any:
        if self._conn is None:
            raise TraciConnectionError("SUMO is not running (start() not called or already closed)")
        return self._conn

    def _guarded(self, fn: Callable[[], T]) -> T:
        self._require_conn()
        try:
            return fn()
        except FatalTraCIError as e:
            self._discard_connection()
            raise TraciConnectionError(f"TraCI connection lost: {e}") from e


class SumoSession:
    """Context manager that ALWAYS closes the simulator, whatever happens inside the block.

    ``with SumoSession(sim, cfg) as s: ...`` — Java equivalent: try-with-resources on an
    AutoCloseable.
    """

    def __init__(self, simulator: TrafficSimulator, cfg: SimulationConfig) -> None:
        self._simulator = simulator
        self._cfg = cfg

    def __enter__(self) -> TrafficSimulator:
        try:
            self._simulator.start(self._cfg)
        except BaseException:
            self._simulator.close()  # a half-started SUMO must not be left running
            raise
        return self._simulator

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        # SC: exception handling — cleanup runs on success AND on any error; returning None
        # means the original exception (if any) keeps propagating.
        self._simulator.close()
