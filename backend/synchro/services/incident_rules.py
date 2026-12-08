"""Turning API/database incident data into incident value objects, and checking it.

``severity`` means: surge multiplier for DEMAND_SURGE, speed limit in km/h for SPEED_RESTRICTION;
the other types take none.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Final

from synchro.domain.enums import IncidentType
from synchro.domain.incidents import (
    DEFAULT_RADIUS_M,
    DEFAULT_SURGE_MULTIPLIER,
    DEFAULT_WORKS_M,
    Accident,
    Breakdown,
    DemandSurge,
    EmergencyVehicle,
    IncidentSpec,
    LaneClosure,
    LocalRain,
    RainShower,
    RoadWorks,
    Smog,
    SpeedRestriction,
)
from synchro.domain.network_spec import NetworkSpec
from synchro.domain.value_objects import TimingLimits
from synchro.errors import ConflictError, DomainValidationError, InvalidTargetError
from synchro.ids import EdgeId, IncidentId
from synchro.sim.network_facts import NetworkFacts

DEFAULT_SPEED_KMH: Final = 10.8  # 3 m/s
SPEED_KMH_RANGE: Final = (5.0, 50.0)
SURGE_RANGE: Final = (1.0, 10.0)  # exclusive lower bound
MAX_INCIDENT_SEC: Final = 3600
# weather is no longer an incident; these only remain to read old rows
WEATHER_INCIDENTS: Final = (IncidentType.RAIN, IncidentType.LOCAL_RAIN, IncidentType.SMOG)
RADIUS_RANGE: Final = (30.0, 200.0)  # metres, local weather
WEATHER_TYPES: Final = (IncidentType.LOCAL_RAIN, IncidentType.SMOG)
LANE_TYPES: Final = (
    IncidentType.LANE_CLOSURE,
    IncidentType.BREAKDOWN,
    IncidentType.ACCIDENT,
    IncidentType.ROAD_WORKS,
    IncidentType.ROAD_BLOCKAGE,
)
WORKS_RANGE: Final = (40.0, 80.0)  # metres


@dataclass(frozen=True, slots=True)
class IncidentData:
    """The stored fields of an incident."""

    type: IncidentType
    target_edge_id: str
    start_at_sec: int
    duration_sec: int
    severity: float | None = None
    lane_index: int | None = None


def resolve(data: IncidentData) -> IncidentData:
    """Check which fields the type allows, and fill in its defaults."""
    severity, lane = data.severity, data.lane_index
    if lane is not None and data.type not in LANE_TYPES:
        raise DomainValidationError(
            f"lane_index applies to LANE_CLOSURE, BREAKDOWN and ACCIDENT only, not {data.type}"
        )
    if data.type in LANE_TYPES:
        lane = 0 if lane is None else lane
    if data.type is IncidentType.DEMAND_SURGE:
        severity = DEFAULT_SURGE_MULTIPLIER if severity is None else severity
        if not SURGE_RANGE[0] < severity <= SURGE_RANGE[1]:
            raise DomainValidationError("DEMAND_SURGE severity (multiplier) must be in (1, 10]")
    elif data.type is IncidentType.SPEED_RESTRICTION:
        severity = DEFAULT_SPEED_KMH if severity is None else severity
        if not SPEED_KMH_RANGE[0] <= severity <= SPEED_KMH_RANGE[1]:
            raise DomainValidationError("SPEED_RESTRICTION severity (km/h) must be 5 to 50")
    elif data.type is IncidentType.ACCIDENT:
        severity = 2.0 if severity in (None, 1.0) else severity
        if severity not in (2.0, 3.0):
            raise DomainValidationError("ACCIDENT severity (vehicles involved) must be 2 or 3")
    elif data.type in (IncidentType.ROAD_WORKS, IncidentType.ROAD_BLOCKAGE):
        severity = DEFAULT_WORKS_M if severity in (None, 1.0) else severity
        if not WORKS_RANGE[0] <= severity <= WORKS_RANGE[1]:
            raise DomainValidationError("ROAD_WORKS severity (stretch in m) must be 40 to 80")
    elif data.type in WEATHER_TYPES:
        severity = DEFAULT_RADIUS_M if severity in (None, 1.0) else severity
        if not RADIUS_RANGE[0] <= severity <= RADIUS_RANGE[1]:
            raise DomainValidationError(f"{data.type} severity (radius in m) must be 30 to 200")
    elif severity not in (None, 1.0):
        raise DomainValidationError(f"{data.type} takes no severity")
    else:
        severity = 1.0
    return IncidentData(
        data.type, data.target_edge_id, data.start_at_sec, data.duration_sec, severity, lane
    )


def to_spec(data: IncidentData, incident_id: int) -> IncidentSpec:
    """The value object the simulation applies."""
    data = resolve(data)
    common = {
        "incident_id": IncidentId(incident_id),
        "target_edge_id": EdgeId(data.target_edge_id),
        "start_at_sec": data.start_at_sec,
        "duration_sec": data.duration_sec,
    }
    severity = data.severity if data.severity is not None else 1.0
    # SC: type casting returns — five concrete classes are returned as the base IncidentSpec;
    # apply_incident later dispatches on the concrete class again.
    match data.type:
        case IncidentType.LANE_CLOSURE:
            return LaneClosure(**common, lane_index=data.lane_index or 0)  # type: ignore[arg-type]
        case IncidentType.ROAD_WORKS | IncidentType.ROAD_BLOCKAGE:
            return RoadWorks(
                **common, lane_index=data.lane_index or 0, length_m=severity  # type: ignore[arg-type]
            )
        case IncidentType.SPEED_RESTRICTION:
            return SpeedRestriction(**common, max_speed_mps=severity / 3.6)  # type: ignore[arg-type]
        case IncidentType.DEMAND_SURGE:
            return DemandSurge(**common, severity=severity)  # type: ignore[arg-type]
        case IncidentType.EMERGENCY_VEHICLE:
            return EmergencyVehicle(**common)  # type: ignore[arg-type]
        case IncidentType.BREAKDOWN:
            return Breakdown(**common, lane_index=data.lane_index or 0)  # type: ignore[arg-type]
        case IncidentType.ACCIDENT:
            return Accident(
                **common, lane_index=data.lane_index or 0, vehicles=int(severity)  # type: ignore[arg-type]
            )
        case IncidentType.RAIN:
            return RainShower(**common)  # type: ignore[arg-type]
        case IncidentType.LOCAL_RAIN:
            return LocalRain(**common, radius_m=severity)  # type: ignore[arg-type]
        case IncidentType.SMOG:
            return Smog(**common, radius_m=severity)  # type: ignore[arg-type]


def validate_timing(data: IncidentData, scenario_duration: int, limits: TimingLimits) -> None:
    """Start inside the scenario; at least one decision interval long."""
    if not 0 <= data.start_at_sec < scenario_duration:
        raise DomainValidationError(
            f"start_at_sec must be between 0 and {scenario_duration - 1} (scenario duration)"
        )
    if not limits.decision_interval <= data.duration_sec <= MAX_INCIDENT_SEC:
        raise DomainValidationError(
            f"incident duration_sec must be {limits.decision_interval} to {MAX_INCIDENT_SEC}"
        )


def validate_target(data: IncidentData, network: NetworkSpec, facts: NetworkFacts) -> None:
    """The edge (and lane) must exist and fit the type (InvalidTargetError, 422)."""
    edge = EdgeId(data.target_edge_id)
    if edge not in network.road_edges:
        raise InvalidTargetError(f"Edge {edge!r} is not a road of network {network.name!r}")
    cars = facts.car_lanes(edge)
    if data.type in LANE_TYPES and (data.lane_index or 0) not in cars:
        raise InvalidTargetError(f"{edge} has car lanes {list(cars)}; no lane {data.lane_index}")
    if data.type is IncidentType.EMERGENCY_VEHICLE:
        enters = any(facts.reachable(o.edge, edge) for o in network.origins)
        leaves = any(facts.reachable(edge, s.edge) for s in network.sinks)
        if not (enters and leaves):
            raise InvalidTargetError(f"No ambulance route through {edge}")


def lane_claims(data: IncidentData, car_lanes: Sequence[int]) -> frozenset[tuple[str, int, str]]:
    """Which (edge, lane, setting) the incident changes; empty for surge and emergency."""
    edge = data.target_edge_id
    if data.type in LANE_TYPES:
        return frozenset({(edge, data.lane_index or 0, "access")})
    if data.type is IncidentType.RAIN:
        return frozenset({(edge, 0, "weather")})
    if data.type is IncidentType.SPEED_RESTRICTION:
        return frozenset((edge, lane, "speed") for lane in car_lanes)
    return frozenset()


def check_no_overlap(
    new: IncidentData, others: Iterable[IncidentData], facts: NetworkFacts
) -> None:
    """ConflictError (409) if ``new`` changes a lane setting another incident holds at that time."""
    claims = lane_claims(new, facts.car_lanes(new.target_edge_id))
    for other in others:
        if other.target_edge_id != new.target_edge_id:
            continue
        together = (
            new.start_at_sec < other.start_at_sec + other.duration_sec
            and other.start_at_sec < new.start_at_sec + new.duration_sec
        )
        if together and claims & lane_claims(other, facts.car_lanes(other.target_edge_id)):
            raise ConflictError(
                f"{new.type} overlaps a {other.type} on the same lane setting of "
                f"{new.target_edge_id}"
            )
