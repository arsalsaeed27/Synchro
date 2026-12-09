"""What each kind of incident does to the simulator (SIMULATION.md §6), dispatched by type.

SC: static vs dynamic binding — ``apply_incident`` is a ``functools.singledispatch`` function: one
handler registered per incident class, and the handler is chosen from the CLASS OF THE ARGUMENT AT
RUN TIME. That is unlike Java overloading, which binds ``apply(LaneClosure)`` or ``apply(Incident)``
at compile time from the declared type; in Java this needs a visitor or ``instanceof`` chain. The
statically bound calls in this project are the ``@staticmethod``s (see SafetyGuard).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from functools import singledispatch
from typing import Final

from synchro.control.live_accidents import LiveCrash
from synchro.control.network_changes import NetworkChanges
from synchro.domain.incidents import (
    Accident,
    Breakdown,
    DemandSurge,
    EmergencyVehicle,
    IncidentSpec,
    LaneClosure,
    LocalRain,
    LocalWeather,
    RainShower,
    RoadWorks,
    Smog,
    SpeedRestriction,
)
from synchro.domain.network_spec import DemandRole, NetworkSpec
from synchro.domain.value_objects import PlannedTrip
from synchro.errors import DomainValidationError, InvalidTargetError
from synchro.ids import EdgeId, LaneId, VehicleId
from synchro.sim.traffic_simulator import TrafficSimulator

log = logging.getLogger(__name__)

MIN_CAPACITY: Final = 0.05
CAR: Final = "car"
AMBULANCE: Final = "ambulance"
BROKEN_DOWN: Final = "breakdown"  # vehicle types the views draw as stalled / crashed
WRECK: Final = "wreck"
WORKS: Final = "works"  # the unmoving markers of road works; the views draw cones instead
WORKS_SPACING_M: Final = 7.0  # too tight for a car to squeeze between two markers
WORKS_MARGIN_M: Final = 3.0
WORKS_SPEED_MPS: Final = 6.0
WORKS_REROUTE_SHARE: Final = 0.3  # of the vehicles still heading there
WRECK_SPACING_M: Final = 4.6  # car length plus the wreck type's tiny gap: bumper to bumper
RAIN_CAPACITY: Final = 0.7
# every vehicle type the incidents hand to the simulator
INCIDENT_VEHICLE_TYPES: Final = (CAR, AMBULANCE, BROKEN_DOWN, WRECK, WORKS)


@dataclass
class Surge:
    """Extra vehicles inserted while a demand surge lasts."""

    per_second: float
    trips: Sequence[PlannedTrip]
    owed: float = 0.0  # fraction of a vehicle accumulated so far
    next_trip: int = 0
    route_ids: dict[tuple[EdgeId, ...], str] = field(default_factory=dict)


@dataclass
class Effect:
    """What the manager must remember about an applied incident."""

    changes: NetworkChanges
    capacity_factor: float = 1.0
    closed_lanes: int = 0  # lane closures: how many of ``total_lanes`` this one closes
    total_lanes: int = 0
    reroute_edge: EdgeId | None = None
    surge: Surge | None = None
    ambulance: VehicleId | None = None
    rear_m: float | None = None  # where the nearest wreck begins (for an ambulance to stop short)


@dataclass(frozen=True, slots=True)
class IncidentContext:
    """Everything a handler may use."""

    sim: TrafficSimulator
    network: NetworkSpec
    changes: NetworkChanges
    planned_trips: Callable[[], Sequence[PlannedTrip]]
    scenario_duration_sec: int


def car_lanes(sim: TrafficSimulator, edge: EdgeId) -> list[LaneId]:
    """Lanes of an edge that cars may use right now (sidewalks and closed lanes excluded)."""
    return [x for x in sim.edge_lanes(edge) if _carries_cars(sim, x)]


def _carries_cars(sim: TrafficSimulator, lane: LaneId) -> bool:
    forbidden = sim.lane_state(lane).disallowed
    return "passenger" not in forbidden and "all" not in forbidden


@singledispatch
def apply_incident(incident: IncidentSpec, ctx: IncidentContext) -> Effect:
    """Apply ``incident``; the fallback rejects kinds nobody registered a handler for."""
    del ctx
    raise DomainValidationError(f"No handler for incident type {type(incident).__name__}")


@apply_incident.register
def _lane_closure(incident: LaneClosure, ctx: IncidentContext) -> Effect:
    lanes = ctx.sim.edge_lanes(incident.target_edge_id)
    if incident.lane_index >= len(lanes):
        raise InvalidTargetError(
            f"{incident.target_edge_id} has {len(lanes)} lanes; no lane {incident.lane_index}"
        )
    lane = lanes[incident.lane_index]
    # lanes cars could use, counting those other closures have already shut
    sidewalks = sum(1 for x in lanes if "pedestrian" not in ctx.sim.lane_state(x).disallowed)
    total = len(lanes) - sidewalks
    ctx.changes.close_lane(lane)
    return Effect(ctx.changes, closed_lanes=1, total_lanes=max(1, total))


@apply_incident.register
def _road_works(incident: RoadWorks, ctx: IncidentContext) -> Effect:
    require_type(ctx.sim, WORKS)
    edge = incident.target_edge_id
    lanes = ctx.sim.edge_lanes(edge)
    open_lanes = car_lanes(ctx.sim, edge)
    if incident.lane_index >= len(lanes) or lanes[incident.lane_index] not in open_lanes:
        raise InvalidTargetError(f"{edge} has no open car lane {incident.lane_index}")
    if len(open_lanes) < 2:
        raise InvalidTargetError(f"Road works need a second lane to pass by; {edge} has one")
    blocked = lanes[incident.lane_index]
    length = ctx.sim.lane_length(blocked)
    stretch = min(incident.length_m, length - 2 * WORKS_MARGIN_M)
    if stretch < WRECK_SPACING_M:
        raise InvalidTargetError(f"{edge} is too short for road works")
    ctx.changes.claim_lane(blocked)
    for lane in open_lanes:
        if lane != blocked:
            ctx.changes.limit_speed(lane, WORKS_SPEED_MPS)  # traffic slows past the works
    # SUMO cannot close part of a lane, so unmoving markers fill the stretch (centred)
    route_id = f"works_{incident.incident_id}"
    ctx.sim.add_route(route_id, (edge,))
    position = (length - stretch) / 2 + WRECK_SPACING_M
    while position <= (length + stretch) / 2:
        ctx.changes.stop_vehicle(route_id, WORKS, incident.lane_index, position)
        position += WORKS_SPACING_M
    ctx.sim.reroute_around(edge, WORKS_REROUTE_SHARE, f"works-{incident.incident_id}")
    return Effect(ctx.changes, closed_lanes=1, total_lanes=len(open_lanes), reroute_edge=edge)


@apply_incident.register
def _speed_restriction(incident: SpeedRestriction, ctx: IncidentContext) -> Effect:
    lanes = car_lanes(ctx.sim, incident.target_edge_id)
    if not lanes:
        raise InvalidTargetError(f"{incident.target_edge_id} has no open lane")
    old = max(ctx.sim.lane_state(x).max_speed for x in lanes)
    for lane in lanes:
        ctx.changes.limit_speed(lane, incident.max_speed_mps)
    factor = max(MIN_CAPACITY, min(1.0, incident.max_speed_mps / old))
    return Effect(ctx.changes, capacity_factor=factor)


def require_type(sim: TrafficSimulator, vtype: str) -> None:
    """Refuse an incident whose vehicle type the simulation does not have."""
    if vtype not in sim.vehicle_types():
        log.error("vehicle type %r is not defined for this network (rebuild the networks)", vtype)
        raise InvalidTargetError(f"Vehicle type {vtype!r} is not defined for this network")


def _stalled(
    incident: IncidentSpec, ctx: IncidentContext, lane_index: int, vtype: str, count: int
) -> Effect:
    """Stand ``count`` vehicles in one lane, the first about two thirds along the edge."""
    require_type(ctx.sim, vtype)
    edge = incident.target_edge_id
    lanes = ctx.sim.edge_lanes(edge)
    if lane_index >= len(lanes) or lanes[lane_index] not in car_lanes(ctx.sim, edge):
        raise InvalidTargetError(f"{edge} has no open car lane {lane_index}")
    total = len(car_lanes(ctx.sim, edge))
    ctx.changes.claim_lane(lanes[lane_index])
    length = ctx.sim.lane_length(lanes[lane_index])
    front = max(min(length - 1.0, count * WRECK_SPACING_M), length * 2 / 3)
    route_id = f"stalled_{incident.incident_id}"
    ctx.sim.add_route(route_id, (edge,))
    for i in range(count):
        position = front - i * WRECK_SPACING_M
        if position >= WRECK_SPACING_M:
            ctx.changes.stop_vehicle(route_id, vtype, lane_index, position)
    rear = front - (count - 1) * WRECK_SPACING_M - 4.3
    return Effect(ctx.changes, closed_lanes=1, total_lanes=max(1, total), rear_m=rear)


@apply_incident.register
def _breakdown(incident: Breakdown, ctx: IncidentContext) -> Effect:
    return _stalled(incident, ctx, incident.lane_index, BROKEN_DOWN, 1)


@apply_incident.register
def _accident(incident: Accident, ctx: IncidentContext) -> Effect:
    return _stalled(incident, ctx, incident.lane_index, WRECK, incident.vehicles)


@apply_incident.register
def _rain(incident: RainShower, ctx: IncidentContext) -> Effect:
    ctx.changes.rain(LaneId("network"))
    return Effect(ctx.changes, capacity_factor=RAIN_CAPACITY)


@apply_incident.register(LocalRain)
@apply_incident.register(Smog)
def _local_weather(incident: LocalWeather, ctx: IncidentContext) -> Effect:
    ctx.changes.slow_zone(incident.target_edge_id, incident.radius_m, incident.speed_factor)
    return Effect(ctx.changes, capacity_factor=incident.speed_factor)


@apply_incident.register
def _live_crash(incident: LiveCrash, ctx: IncidentContext) -> Effect:
    require_type(ctx.sim, WRECK)
    total = len(car_lanes(ctx.sim, incident.target_edge_id))
    ctx.changes.wreck(incident.follower, incident.leader, incident.into_stalled)
    rear = ctx.sim.lane_position(incident.leader) - 4.3
    return Effect(ctx.changes, closed_lanes=1, total_lanes=max(1, total), rear_m=rear)


@apply_incident.register
def _demand_surge(incident: DemandSurge, ctx: IncidentContext) -> Effect:
    through = [p for p in ctx.planned_trips() if incident.target_edge_id in p.edges]
    if not through:
        raise InvalidTargetError(f"No planned traffic uses {incident.target_edge_id}")
    require_type(ctx.sim, CAR)
    extra = (incident.severity - 1.0) * len(through)
    return Effect(ctx.changes, surge=Surge(extra / ctx.scenario_duration_sec, through))


@apply_incident.register
def _emergency_vehicle(incident: EmergencyVehicle, ctx: IncidentContext) -> Effect:
    require_type(ctx.sim, AMBULANCE)
    route = emergency_route(ctx, incident.target_edge_id)
    route_id = f"emergency_{incident.incident_id}"
    ctx.sim.add_route(route_id, route)
    added = ctx.sim.add_vehicles(route_id, 1, AMBULANCE)
    if not added:
        raise InvalidTargetError(f"The ambulance cannot enter: its way in is closed ({route[0]})")
    return Effect(ctx.changes, ambulance=added[0])


def emergency_route(ctx: IncidentContext, via: EdgeId) -> tuple[EdgeId, ...]:
    """A route from the network's fringe, through ``via``, to the fringe again.

    Main-road entrances and exits are preferred, so the ambulance drives the corridor.
    """

    def main_first(role: DemandRole) -> tuple[int, str]:
        return (0 if role.role.startswith("main") else 1, role.edge)

    for origin in sorted(ctx.network.origins, key=main_first):
        head = ctx.sim.find_route(origin.edge, via)
        if not head:
            continue
        for sink in sorted(ctx.network.sinks, key=main_first):
            if sink.node == origin.node:
                continue
            tail = ctx.sim.find_route(via, sink.edge)
            if tail:
                return (*head, *tail[1:])
    raise InvalidTargetError(f"No route through {via} from the edge of the network")
