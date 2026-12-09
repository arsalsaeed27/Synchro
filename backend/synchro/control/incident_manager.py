"""IncidentManager (F4): applies, tracks and clears incidents during one run.

It is the runner's incident source (``apply_pending`` / ``clear_expired`` / ``maintain`` /
``restore_all``) and the controllers' incident view (capacity factors and notes).
"""

from __future__ import annotations

import logging
import queue
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass

from synchro.control.incident_effects import (
    AMBULANCE,
    CAR,
    WORKS_REROUTE_SHARE,
    Effect,
    IncidentContext,
    Surge,
    apply_incident,
)
from synchro.control.network_changes import Claims, NetworkChanges
from synchro.domain.enums import IncidentType
from synchro.domain.incidents import Accident, ClearIncident, IncidentSpec
from synchro.domain.network_spec import NetworkSpec
from synchro.domain.value_objects import EmergencyAlert, PlannedTrip
from synchro.errors import ConflictError, DomainValidationError, InvalidTargetError, SimulationError
from synchro.ids import EdgeId, IncidentId, TlsId, VehicleId
from synchro.response_config import CLEARS_SOONER_SHARE, DISPATCH_DELAY_SEC, PARK_BEFORE_WRECK_M
from synchro.sim.traffic_simulator import TrafficSimulator

log = logging.getLogger(__name__)

BLOCKING = (
    IncidentType.ROAD_WORKS,
    IncidentType.ACCIDENT,
    IncidentType.BREAKDOWN,
    IncidentType.LANE_CLOSURE,
)

REROUTE_INTERVAL_SEC = 10
PREEMPT_DISTANCE_M = 150.0  # SIMULATION.md §7
IncidentMessage = IncidentSpec | ClearIncident


@dataclass
class Responder:
    """The ambulance sent to one accident."""

    edge: EdgeId
    stop_pos: float
    dispatch_at: float
    sent_at: float | None = None
    vehicle: VehicleId | None = None
    exit: EdgeId | None = None
    arrived_at: float | None = None


class IncidentManager:
    """State of the incidents of one run. Not shared between threads; the queue is."""

    def __init__(
        self,
        network: NetworkSpec,
        *,
        scenario_duration_sec: int,
        planned_trips: Callable[[], Sequence[PlannedTrip]] = tuple,
        preempt_distance_m: float = PREEMPT_DISTANCE_M,
    ) -> None:
        self._network = network
        self.preempt_distance_m = preempt_distance_m
        self._signals = {j.tls_id: j for j in network.junctions}
        self._alerts: dict[TlsId, EmergencyAlert] = {}
        self._duration = scenario_duration_sec
        self._load_trips = planned_trips
        self._trips: tuple[PlannedTrip, ...] | None = None
        self._scheduled: list[IncidentSpec] = []  # accepted, not started yet
        self._active: dict[IncidentId, tuple[IncidentSpec, Effect]] = {}
        self._cancelled: set[IncidentId] = set()
        self._claims: Claims = {}
        self.rejected: list[tuple[IncidentSpec, str]] = []
        self._responders: dict[IncidentId, Responder] = {}
        self._end_at: dict[IncidentId, float] = {}  # earlier ends, once an ambulance is there
        self.run_notes: list[dict[str, object]] = []  # for the run's events; drained by the runner

    # --------------------------------------------------------------------------- the source
    def validate(self, incident: IncidentSpec) -> None:
        """Reject an incident whose target is not a road of this network (API: 422)."""
        if incident.target_edge_id not in self._network.road_edges:
            raise InvalidTargetError(
                f"Edge {incident.target_edge_id!r} is not in network {self._network.name!r}"
            )

    @property
    def active(self) -> tuple[IncidentSpec, ...]:
        """Incidents in effect right now."""
        # SC: defensive copy — a new tuple, so callers cannot change the manager's own state.
        return tuple(incident for incident, _ in self._active.values())

    def blocking(self, t: float, within_sec: int) -> tuple[IncidentSpec, ...]:
        """Traffic-blocking incidents running now, or due to start within ``within_sec``."""
        due = [i for i in self._scheduled if i.start_at_sec < t + within_sec]
        return tuple(i for i in (*self.active, *due) if i.kind in BLOCKING)

    def apply_pending(
        self, incident_queue: queue.Queue[IncidentMessage], sim: TrafficSimulator, t: float
    ) -> list[IncidentSpec]:
        """Take new messages off the queue and apply every incident that is due at ``t``."""
        self._receive(incident_queue)
        applied = []
        for incident in [i for i in self._scheduled if i.start_at_sec <= t]:
            self._scheduled.remove(incident)
            try:
                self._apply(incident, sim)
            except (ConflictError, DomainValidationError) as e:
                # a refused incident must not end the run; TraCI/SUMO failures still do
                log.warning("incident %s rejected: %s", incident.incident_id, e.message)
                self.rejected.append((incident, e.message))
            else:
                applied.append(incident)
        return applied

    def _receive(self, incident_queue: queue.Queue[IncidentMessage]) -> None:
        while True:
            try:
                message = incident_queue.get_nowait()
            except queue.Empty:
                return
            if isinstance(message, ClearIncident):
                self._cancelled.add(message.incident_id)
                self._scheduled = [
                    i for i in self._scheduled if i.incident_id != message.incident_id
                ]
            else:
                self._scheduled.append(message)

    def _apply(self, incident: IncidentSpec, sim: TrafficSimulator) -> None:
        if incident.incident_id in self._active:
            raise ConflictError(f"Incident {incident.incident_id} is already active")
        self.validate(incident)
        # SC: context manager — a failure inside the block undoes whatever was already changed.
        with NetworkChanges(sim, self._claims, incident.incident_id) as changes:
            context = IncidentContext(
                sim, self._network, changes, self._planned_trips, self._duration
            )
            effect = apply_incident(incident, context)
        self._active[incident.incident_id] = (incident, effect)
        if isinstance(incident, Accident) and effect.rear_m is not None:
            self._responders[incident.incident_id] = Responder(
                incident.target_edge_id,
                max(2.0, effect.rear_m - PARK_BEFORE_WRECK_M),
                incident.start_at_sec + DISPATCH_DELAY_SEC,
            )

    def _planned_trips(self) -> tuple[PlannedTrip, ...]:
        if self._trips is None:
            self._trips = tuple(self._load_trips())
        return self._trips

    def clear_expired(self, t: float, sim: TrafficSimulator) -> list[IncidentSpec]:
        """End incidents whose duration is over or that were asked to be cleared."""
        due = [
            incident
            for incident, _ in self._active.values()
            if t >= self._end_at.get(incident.incident_id, incident.end_at_sec)
            or incident.incident_id in self._cancelled
        ]
        for incident in due:
            self._clear(incident.incident_id)
            self._send_home(incident.incident_id, sim)
        return due

    def maintain(self, t: float, sim: TrafficSimulator, arrived: Collection[VehicleId]) -> None:
        """Per-step work: insert surge vehicles, reroute around blockages, spot arrivals."""
        self._respond(t, sim)
        for incident_id, (_, effect) in self._active.items():
            if effect.surge is not None:
                self._insert_surge(sim, incident_id, effect.surge)
            if effect.reroute_edge is not None and int(t) % REROUTE_INTERVAL_SEC == 0:
                sim.reroute_around(effect.reroute_edge, WORKS_REROUTE_SHARE, f"works-{incident_id}")
            if effect.ambulance is not None and effect.ambulance in arrived:
                self._cancelled.add(incident_id)  # cleared in the next step
        self._watch_ambulances(sim)

    # ------------------------------------------------------------------------- ambulances
    def _depots(self) -> list[tuple[EdgeId, EdgeId]]:
        """(entrance, exit) at each point where roads leave the map: an ambulance comes in at the
        first and goes out by the second, which meet at the same spot."""
        exits = {s.node: s.edge for s in self._network.sinks}
        return [(o.edge, exits[o.node]) for o in self._network.origins if o.node in exits]

    def _respond(self, t: float, sim: TrafficSimulator) -> None:
        """Dispatch ambulances after their delay; note arrivals and shorten the accident."""
        for incident_id, r in self._responders.items():
            if r.vehicle is None and r.sent_at is None and t >= r.dispatch_at:
                self._dispatch(incident_id, r, sim, t)
            elif r.vehicle is not None and r.arrived_at is None and sim.vehicle_stopped(r.vehicle):
                r.arrived_at = t
                end = self._end_at.get(incident_id, self._active[incident_id][0].end_at_sec)
                self._end_at[incident_id] = t + max(0.0, end - t) * (1 - CLEARS_SOONER_SHARE)
                self.run_notes.append(
                    {
                        "type": "AMBULANCE_ARRIVED",
                        "time_sec": int(t),
                        "incident_id": int(incident_id),
                    }
                )

    def _dispatch(
        self, incident_id: IncidentId, r: Responder, sim: TrafficSimulator, t: float
    ) -> None:
        r.sent_at = t
        options = [
            (length, entrance, leave)
            for entrance, leave in self._depots()
            if (length := sim.route_length(entrance, r.edge)) is not None
        ]
        if not options:
            log.warning("no ambulance can reach %s", r.edge)
            return
        _, entrance, point_exit = min(options)
        r.exit = self._reachable_exit(r.edge, point_exit, sim)
        route = sim.find_route(entrance, r.edge)
        route_id = f"ambulance_{incident_id}"
        sim.add_route(route_id, route)
        added = sim.add_vehicles(route_id, 1, AMBULANCE)
        if not added:
            return
        r.vehicle = added[0]
        sim.stop_beside(r.vehicle, r.edge, r.stop_pos)
        self.run_notes.append(
            {
                "type": "AMBULANCE_DISPATCHED",
                "time_sec": int(t),
                "incident_id": int(incident_id),
                "from": entrance,
            }
        )

    def _reachable_exit(
        self, from_edge: EdgeId, preferred: EdgeId, sim: TrafficSimulator
    ) -> EdgeId | None:
        """The exit at the ambulance's entrance if the way is open, else the nearest open one."""
        exits = [s.edge for s in self._network.sinks]
        if preferred in exits and (
            from_edge == preferred or sim.route_length(from_edge, preferred)
        ):
            return preferred
        open_exits: list[tuple[float, EdgeId]] = []
        for e in exits:
            length = 0.0 if e == from_edge else sim.route_length(from_edge, e)
            if length is not None:
                open_exits.append((length, e))
        return min(open_exits)[1] if open_exits else None

    def _send_home(self, incident_id: IncidentId, sim: TrafficSimulator) -> None:
        """The accident is over: the ambulance leaves the map by the exit at its entrance."""
        r = self._responders.pop(incident_id, None)
        self._end_at.pop(incident_id, None)
        if r is not None and r.vehicle is not None and r.exit is not None:
            sim.send_home(r.vehicle, r.exit)

    def _watch_ambulances(self, sim: TrafficSimulator) -> None:
        """Which junctions have an ambulance within pre-emption distance right now."""
        alerts: dict[TlsId, EmergencyAlert] = {}
        responding = [r.vehicle for r in self._responders.values() if r.vehicle is not None]
        for ambulance in [e.ambulance for _, e in self._active.values()] + responding:
            if ambulance is None:
                continue
            ahead = sim.vehicle_signal_ahead(ambulance)
            if ahead is None or ahead.distance_m > self.preempt_distance_m:
                continue
            junction = self._signals.get(ahead.tls_id)
            if junction is None or ahead.link_index >= len(junction.signal_links):
                continue
            nearest = alerts.get(ahead.tls_id)
            if nearest is None or ahead.distance_m < nearest.distance_m:
                alerts[ahead.tls_id] = EmergencyAlert(
                    ambulance, junction.signal_links[ahead.link_index], ahead.distance_m
                )
        self._alerts = alerts

    def _insert_surge(self, sim: TrafficSimulator, incident_id: IncidentId, surge: Surge) -> None:
        surge.owed += surge.per_second
        while surge.owed >= 1.0:
            surge.owed -= 1.0
            trip = surge.trips[surge.next_trip % len(surge.trips)]
            surge.next_trip += 1
            route_id = surge.route_ids.get(trip.edges)
            if route_id is None:
                route_id = f"surge_{incident_id}_{len(surge.route_ids)}"
                sim.add_route(route_id, trip.edges)
                surge.route_ids[trip.edges] = route_id
            # wagons need their bus stop, so a surge sends a car instead
            sim.add_vehicles(route_id, 1, CAR if trip.vtype == "wagon" else trip.vtype)

    def _clear(self, incident_id: IncidentId) -> None:
        _, effect = self._active.pop(incident_id)
        self._cancelled.discard(incident_id)
        if effect.ambulance is not None:
            self._alerts = {
                tls: a for tls, a in self._alerts.items() if a.vehicle_id != effect.ambulance
            }
        effect.changes.rollback()

    def restore_all(self, sim: TrafficSimulator) -> list[IncidentSpec]:
        """Undo every active incident, newest first; every one is attempted."""
        del sim
        cleared = []
        failures: list[SimulationError] = []
        for incident_id in reversed(list(self._active)):
            incident = self._active[incident_id][0]
            try:
                self._clear(incident_id)
            except SimulationError as e:
                failures.append(e)
            else:
                cleared.append(incident)
        if failures:
            raise SimulationError(f"{len(failures)} incident(s) not restored") from failures[0]
        return cleared

    # ----------------------------------------------------------------------------- the view
    def get_capacity_factors(self, tls_id: TlsId) -> dict[str, float]:
        """Capacity factor of every approach an active incident reduces (1.0 = not listed)."""
        factors: dict[str, float] = {}
        for approach in self._network.junction(tls_id).approaches:
            factor = 1.0
            closed: dict[str, tuple[int, int]] = {}  # edge -> (closed lanes, total lanes)
            for incident, effect in self._active.values():
                if incident.target_edge_id not in approach.upstream_edges:
                    continue
                if effect.closed_lanes:
                    count, _ = closed.get(incident.target_edge_id, (0, 0))
                    closed[incident.target_edge_id] = (
                        count + effect.closed_lanes,
                        effect.total_lanes,
                    )
                else:
                    factor *= effect.capacity_factor
            for count, total in closed.values():
                factor *= max(0.0, 1.0 - count / total)
            if factor < 1.0:
                factors[approach.id] = factor
        return factors

    def notes(self, tls_id: TlsId) -> tuple[str, ...]:
        """One line per active incident that matters to this junction."""
        junction = self._network.junction(tls_id)
        factors = self.get_capacity_factors(tls_id)
        downstream = {
            edge.id
            for link in self._network.links
            if link.from_tls == tls_id
            for edge in link.edges
        }
        notes = []
        for incident, effect in self._active.values():
            if effect.ambulance is not None:
                continue  # pre-emption explains itself
            arms = [
                a.id for a in junction.approaches if incident.target_edge_id in a.upstream_edges
            ]
            for arm in arms:
                capacity = factors.get(arm)
                suffix = f", Arm {arm} capacity {capacity:.0%}" if capacity is not None else ""
                notes.append(f"INCIDENT: {incident.describe()}{suffix}")
            if not arms and incident.target_edge_id in downstream:
                notes.append(f"INCIDENT downstream: {incident.describe()}")
        return tuple(notes)

    def emergency_alert(self, tls_id: TlsId) -> EmergencyAlert | None:
        """The nearest ambulance within pre-emption distance of ``tls_id``."""
        return self._alerts.get(tls_id)

    def emergency_approach(self, tls_id: TlsId) -> str | None:
        """Arm of an approaching ambulance (Phase 2 ``emergencyApproach``)."""
        alert = self._alerts.get(tls_id)
        return None if alert is None else alert.approach
