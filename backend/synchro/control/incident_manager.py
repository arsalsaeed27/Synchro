"""IncidentManager (F4): applies, tracks and clears incidents during one run.

It is the runner's incident source (``apply_pending`` / ``clear_expired`` / ``maintain`` /
``restore_all``) and the controllers' incident view (capacity factors and notes).
"""

from __future__ import annotations

import logging
import math
import queue
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from typing import Any

from synchro.control.incident_effects import (
    AMBULANCE,
    CAR,
    WORKS_REROUTE_SHARE,
    Effect,
    IncidentContext,
    Surge,
    apply_incident,
    car_lanes,
)
from synchro.control.network_changes import Claims, NetworkChanges
from synchro.domain.enums import IncidentType
from synchro.domain.incidents import Accident, ClearIncident, IncidentSpec
from synchro.domain.network_spec import NetworkSpec
from synchro.domain.value_objects import EmergencyAlert, PlannedTrip
from synchro.errors import (
    ConflictError,
    DomainValidationError,
    InvalidTargetError,
    SimulationError,
    SimulatorCommandError,
)
from synchro.ids import EdgeId, IncidentId, TlsId, VehicleId
from synchro.response_config import CLEARS_SOONER_SHARE, DISPATCH_DELAY_SEC, PARK_BEFORE_WRECK_M
from synchro.sim.network_facts import network_facts
from synchro.sim.traffic_simulator import TrafficSimulator

log = logging.getLogger(__name__)

ARRIVE_NEAR_M = 40.0  # an ambulance this close to its stop, standing, has arrived

BLOCKING = (
    IncidentType.ROAD_WORKS,
    IncidentType.ACCIDENT,
    IncidentType.BREAKDOWN,
    IncidentType.LANE_CLOSURE,
)

REROUTE_INTERVAL_SEC = 10
PREEMPT_DISTANCE_M = 150.0  # SIMULATION.md §7
IncidentMessage = IncidentSpec | ClearIncident


def _unit(shape: list[tuple[float, float]], end: bool) -> tuple[float, float]:
    (x0, y0), (x1, y1) = (shape[-2], shape[-1]) if end else (shape[0], shape[1])
    length = math.hypot(x1 - x0, y1 - y0) or 1.0
    return (x1 - x0) / length, (y1 - y0) / length


def _turns_round(a: Any, b: Any) -> bool:
    """Whether going from edge ``a`` to edge ``b`` sends a vehicle back the way it came (a U-turn
    or a loop turn): the new direction is nearly opposite the old one."""
    (ax, ay), (bx, by) = _unit(a.getShape(), True), _unit(b.getShape(), False)
    return bool(ax * bx + ay * by < -0.5)


@dataclass
class Responder:
    """The ambulance sent to one accident."""

    edge: EdgeId
    stop_pos: float
    dispatch_at: float
    sent_at: float | None = None
    vehicle: VehicleId | None = None
    exit: EdgeId | None = None
    started_at: float | None = None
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
            except (ConflictError, DomainValidationError, SimulatorCommandError) as e:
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
            self._send_home(incident.incident_id, sim, t)
        return due

    def maintain(self, t: float, sim: TrafficSimulator, arrived: Collection[VehicleId]) -> None:
        """Per-step work: insert surge vehicles, reroute around blockages, spot arrivals."""
        try:
            self._respond(t, sim)
        except SimulatorCommandError as e:
            self._failed(t, None, f"the ambulance response: {e.message}")
            self._responders.clear()  # no more attempts for these accidents
        for incident_id, (_, effect) in list(self._active.items()):
            try:
                if effect.surge is not None:
                    self._insert_surge(sim, incident_id, effect.surge)
                if effect.reroute_edge is not None and int(t) % REROUTE_INTERVAL_SEC == 0:
                    sim.reroute_around(
                        effect.reroute_edge, WORKS_REROUTE_SHARE, f"works-{incident_id}"
                    )
            except SimulatorCommandError as e:
                effect.surge = effect.reroute_edge = None  # this part of the incident is dropped
                self._failed(t, incident_id, e.message)
            if effect.ambulance is not None and effect.ambulance in arrived:
                self._cancelled.add(incident_id)  # cleared in the next step
        self._watch_ambulances(sim)

    # ------------------------------------------------------------------------- ambulances
    def _depots(self) -> list[tuple[EdgeId, EdgeId | None]]:
        """(entrance, exit) at each place where roads meet the edge of the map.

        An ambulance comes in at the first and, where the road has a way out at the same spot, goes
        out by the second. A one-way entrance has none; its ambulance uses the nearest other exit.
        """
        exits = {s.node: s.edge for s in self._network.sinks}
        return [(o.edge, exits.get(o.node)) for o in self._network.origins]

    # SC: exception handling — a failing incident is caught where it happens, logged and recorded;
    # the run itself carries on (Java: catch inside the loop, not around it).
    def _failed(self, t: float, incident_id: IncidentId | None, reason: str) -> None:
        """Log the failure and keep it in the run's events; the run goes on."""
        log.error("incident %s failed: %s", incident_id, reason)
        note: dict[str, object] = {"type": "INCIDENT_FAILED", "time_sec": int(t), "reason": reason}
        if incident_id is not None:
            note["incident_id"] = int(incident_id)
        self.run_notes.append(note)

    def _clean_route(self, start: EdgeId, end: EdgeId) -> tuple[EdgeId, ...] | None:
        """The fastest way between two roads that never turns round, or None.

        Planned on the map itself, so impossible pairs cost nothing and print no warnings.
        """
        facts = network_facts(self._network.net_file)
        if start == end:
            return (start,)
        route = tuple(EdgeId(e) for e in facts.path(start, end))
        if not route:
            return None
        edges = [facts.net.getEdge(e) for e in route]
        return (
            None
            if any(_turns_round(a, b) for a, b in zip(edges, edges[1:], strict=False))
            else route
        )

    def _respond(self, t: float, sim: TrafficSimulator) -> None:
        """Dispatch ambulances after their delay; note start, arrival and the accident's end."""
        for incident_id, r in self._responders.items():
            if r.vehicle is None and r.sent_at is None and t >= r.dispatch_at:
                self._dispatch(incident_id, r, sim, t)
            elif r.vehicle is not None and r.started_at is None and sim.vehicle_present(r.vehicle):
                r.started_at = t
                self._note("AMBULANCE_STARTED", t, incident_id)
            elif r.vehicle is not None and r.arrived_at is None and self._arrived(r, sim):
                r.arrived_at = t
                end = self._end_at.get(incident_id, self._active[incident_id][0].end_at_sec)
                self._end_at[incident_id] = t + max(0.0, end - t) * (1 - CLEARS_SOONER_SHARE)
                self._note("AMBULANCE_ARRIVED", t, incident_id)

    @staticmethod
    def _arrived(r: Responder, sim: TrafficSimulator) -> bool:
        """At its stop, or standing on the accident's road within reach of it.

        Where cars are queued at the wreck and the road has no free lane, the ambulance waits in the
        queue: it never drives through other vehicles.
        """
        if r.vehicle is None:
            return False
        if sim.vehicle_stopped(r.vehicle):
            return True
        where = sim.vehicle_progress(r.vehicle)
        if where is None:
            return False
        road, position, speed = where
        return road == r.edge and position >= r.stop_pos - ARRIVE_NEAR_M and speed < 0.5

    def _note(self, kind: str, t: float, incident_id: IncidentId, **more: object) -> None:
        self.run_notes.append(
            {"type": kind, "time_sec": int(t), "incident_id": int(incident_id), **more}
        )

    def _dispatch(
        self, incident_id: IncidentId, r: Responder, sim: TrafficSimulator, t: float
    ) -> None:
        r.sent_at = t
        facts = network_facts(self._network.net_file)
        options = []
        for entrance, leave in self._depots():
            route = self._clean_route(entrance, r.edge)
            if route is not None:
                options.append((sum(facts.length(e) for e in route), entrance, leave, route))
        if not options:
            log.warning("no ambulance can reach %s without turning round", r.edge)
            self._note("AMBULANCE_NOT_SENT", t, incident_id, reason="no route", edge=r.edge)
            return
        _, entrance, point_exit, route = min(options)
        r.exit = self._reachable_exit(r.edge, point_exit)
        route_id = f"ambulance_{incident_id}"
        sim.add_route(route_id, route)
        added = sim.add_vehicles(route_id, 1, AMBULANCE)
        if not added:
            self._note("AMBULANCE_NOT_SENT", t, incident_id, reason="could not enter", edge=r.edge)
            return
        r.vehicle = added[0]
        lanes = car_lanes(sim, r.edge)
        # the kerb-most lane a car may use (a school road has a pavement lane first)
        lane_index = sim.edge_lanes(r.edge).index(lanes[0]) if lanes else 0
        sim.stop_beside(r.vehicle, r.edge, r.stop_pos, lane_index)
        self._note("AMBULANCE_DISPATCHED", t, incident_id, point=entrance, exit=r.exit)

    def _reachable_exit(self, from_edge: EdgeId, preferred: EdgeId | None) -> EdgeId | None:
        """The exit at the ambulance's entrance if the way is open, else the nearest open one."""
        facts = network_facts(self._network.net_file)
        exits = [s.edge for s in self._network.sinks]
        ordered = [e for e in (preferred, *sorted(exits, key=str)) if e is not None]
        best: tuple[float, EdgeId] | None = None
        for e in ordered:
            route = (from_edge,) if e == from_edge else self._clean_route(from_edge, e)
            if route is None:
                continue
            length = sum(facts.length(x) for x in route)
            # the entrance's own exit wins whenever it is open
            if e == preferred:
                return e
            best = min(best, (length, e)) if best else (length, e)
        return best[1] if best else None

    def _send_home(self, incident_id: IncidentId, sim: TrafficSimulator, t: float) -> None:
        """The accident is over: the ambulance leaves the map by a real exit."""
        r = self._responders.pop(incident_id, None)
        self._end_at.pop(incident_id, None)
        if r is not None and r.vehicle is not None and r.exit is not None:
            sim.send_home(r.vehicle, r.exit)
            self._note("AMBULANCE_DEPARTED", t, incident_id, exit=r.exit)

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
