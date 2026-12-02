"""Eclipse SUMO through TraCI. This is the ONLY module in SYNCHRO that imports ``traci``.

Detector readings are fetched with TraCI subscriptions (one batched reply per step instead of one
call per detector). Signals are driven phase by phase: every ``set_phase`` also sets a very long
phase duration, so SUMO never advances a signal on its own while the runner is in control.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from functools import partial
from types import TracebackType
from typing import Any, Final, TypeVar

import traci
import traci.constants as tc
from traci.exceptions import FatalTraCIError, TraCIException

from synchro.config import Settings
from synchro.domain.network_spec import ApproachSpec, JunctionSpec
from synchro.domain.value_objects import CompletedTrip, JunctionState
from synchro.errors import SumoStartError, TraciConnectionError
from synchro.ids import EdgeId, LaneId, TlsId, VehicleId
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
            c.vehicle.subscribe(vid, [tc.VAR_WAITING_TIME, tc.VAR_ACCUMULATED_WAITING_TIME])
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
        vehicles = c.vehicle.getAllSubscriptionResults()
        for vid, values in vehicles.items():
            self._wait[vid] = float(values[tc.VAR_WAITING_TIME])
            self._acc_wait[vid] = float(values[tc.VAR_ACCUMULATED_WAITING_TIME])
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

    # ------------------------------------------------------------------------------- signals
    def read_junction_state(self, tls_id: TlsId) -> JunctionState:
        """Detector readings for one junction (from this step's subscription results)."""
        junction = self._junctions[tls_id]
        queues: dict[str, int] = {}
        waits: dict[str, float] = {}
        arrivals: dict[str, int] = {}
        for a in junction.approaches:
            if a.kind == "vehicle":
                queues[a.id], waits[a.id] = self._vehicle_queue(a)
            else:
                queues[a.id], waits[a.id] = self._guarded(partial(self._pedestrian_queue, a))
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

    def _pedestrian_queue(self, approach: ApproachSpec) -> tuple[int, float]:
        c = self._conn
        waits = [
            float(c.person.getWaitingTime(p))
            for wa in approach.walkingareas
            for p in c.edge.getLastStepPersonIDs(wa)
            if c.person.getNextEdge(p) in approach.crossings
        ]
        return len(waits), (sum(waits) / len(waits) if waits else 0.0)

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

    def add_vehicles(self, route_id: str, n: int, vtype: str) -> None:
        """Insert ``n`` vehicles on an existing route, departing now."""

        def add() -> None:
            for k in range(n):
                vid = f"{route_id}.added.{int(self._now)}.{k}"
                self._conn.vehicle.add(vid, route_id, typeID=vtype, depart="now")

        self._guarded(add)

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
