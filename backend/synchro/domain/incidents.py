"""Incident value objects (SIMULATION.md §6) and the events they raise.

``IncidentSpec`` is the common, frozen base; one subclass per kind. They describe *what* should
happen; ``control/incident_manager.py`` applies them to a simulator. (The database entity named
``Incident`` arrives in M3, hence the ``Spec`` suffix.)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import ClassVar, Final, Literal

from synchro.domain.enums import IncidentType
from synchro.errors import DomainValidationError
from synchro.ids import EdgeId, IncidentId

DEFAULT_WORKS_M: Final = 60.0
DEFAULT_SURGE_MULTIPLIER: Final = 2.5  # SIMULATION.md §6: demand ×2.5 for the duration


# SC: immutability — every incident is a frozen dataclass; "changing" one means making a new one
# (dataclasses.replace), so the manager, the runner and listeners can share it safely.
@dataclass(frozen=True, slots=True, kw_only=True)
class IncidentSpec:
    """Common data of every incident: where, when and for how long."""

    kind: ClassVar[IncidentType]

    incident_id: IncidentId
    target_edge_id: EdgeId
    start_at_sec: int = 0
    duration_sec: int = 300

    def __post_init__(self) -> None:
        if not self.target_edge_id:
            raise DomainValidationError("An incident needs a target edge")
        if self.start_at_sec < 0:
            raise DomainValidationError(f"start_at_sec must be >= 0, got {self.start_at_sec}")
        if self.duration_sec <= 0:
            raise DomainValidationError(f"duration_sec must be > 0, got {self.duration_sec}")

    @property
    def end_at_sec(self) -> int:
        """Simulation second at which the incident expires."""
        return self.start_at_sec + self.duration_sec

    def describe(self) -> str:
        """Short human-readable label used in decision reasons."""
        return f"{type(self).__name__} on {self.target_edge_id}"


@dataclass(frozen=True, slots=True, kw_only=True)
class LaneClosure(IncidentSpec):
    """One lane of an edge is closed to all vehicles."""

    kind: ClassVar[IncidentType] = IncidentType.LANE_CLOSURE
    lane_index: int = 0

    def __post_init__(self) -> None:
        IncidentSpec.__post_init__(self)
        if self.lane_index < 0:
            raise DomainValidationError(f"lane_index must be >= 0, got {self.lane_index}")

    def describe(self) -> str:
        """E.g. 'lane 0 closed on eb_j2_u'."""
        return f"lane {self.lane_index} closed on {self.target_edge_id}"


@dataclass(frozen=True, slots=True, kw_only=True)
class RoadWorks(IncidentSpec):
    """Works on one lane over a stretch of road; the other lane stays open."""

    kind: ClassVar[IncidentType] = IncidentType.ROAD_WORKS
    duration_sec: int = 600
    lane_index: int = 0
    length_m: float = DEFAULT_WORKS_M

    def __post_init__(self) -> None:
        IncidentSpec.__post_init__(self)
        if not math.isfinite(self.length_m) or self.length_m <= 0:
            raise DomainValidationError(f"length_m must be > 0, got {self.length_m}")

    def describe(self) -> str:
        """E.g. 'road works on lane 0 of eb_j3_e'."""
        return f"road works on lane {self.lane_index} of {self.target_edge_id}"


@dataclass(frozen=True, slots=True, kw_only=True)
class SpeedRestriction(IncidentSpec):
    """A temporary lower speed limit on an edge (water on the road, road works)."""

    kind: ClassVar[IncidentType] = IncidentType.SPEED_RESTRICTION
    max_speed_mps: float = 3.0

    def __post_init__(self) -> None:
        IncidentSpec.__post_init__(self)
        if not math.isfinite(self.max_speed_mps) or self.max_speed_mps <= 0:
            raise DomainValidationError(f"max_speed_mps must be > 0, got {self.max_speed_mps}")

    def describe(self) -> str:
        """E.g. 'speed limit 11 km/h on eb_j2_u'."""
        return f"speed limit {self.max_speed_mps * 3.6:.0f} km/h on {self.target_edge_id}"


@dataclass(frozen=True, slots=True, kw_only=True)
class DemandSurge(IncidentSpec):
    """Traffic on routes through the target edge is multiplied while the incident lasts."""

    kind: ClassVar[IncidentType] = IncidentType.DEMAND_SURGE
    severity: float = DEFAULT_SURGE_MULTIPLIER

    def __post_init__(self) -> None:
        IncidentSpec.__post_init__(self)
        if not math.isfinite(self.severity) or self.severity <= 1.0:
            raise DomainValidationError(f"surge multiplier must be > 1, got {self.severity}")

    def describe(self) -> str:
        """E.g. 'demand x2.5 through eb_j2_u'."""
        return f"demand x{self.severity:g} through {self.target_edge_id}"


@dataclass(frozen=True, slots=True, kw_only=True)
class EmergencyVehicle(IncidentSpec):
    """One ambulance drives a route through the target edge and gets signal pre-emption."""

    kind: ClassVar[IncidentType] = IncidentType.EMERGENCY_VEHICLE

    def describe(self) -> str:
        """E.g. 'ambulance via eb_j2_u'."""
        return f"ambulance via {self.target_edge_id}"


@dataclass(frozen=True, slots=True, kw_only=True)
class Breakdown(IncidentSpec):
    """A vehicle stands broken down in one lane until the incident ends."""

    kind: ClassVar[IncidentType] = IncidentType.BREAKDOWN
    lane_index: int = 0

    def describe(self) -> str:
        """E.g. 'breakdown in lane 0 of eb_j3_e'."""
        return f"breakdown in lane {self.lane_index} of {self.target_edge_id}"


@dataclass(frozen=True, slots=True, kw_only=True)
class Accident(IncidentSpec):
    """Two or three crashed vehicles stand nose to tail in one lane."""

    kind: ClassVar[IncidentType] = IncidentType.ACCIDENT
    lane_index: int = 0
    vehicles: int = 2

    def __post_init__(self) -> None:
        IncidentSpec.__post_init__(self)
        if self.vehicles not in (2, 3):
            raise DomainValidationError(f"an accident has 2 or 3 vehicles, got {self.vehicles}")

    def describe(self) -> str:
        """E.g. '3-car accident in lane 1 of eb_j3_e'."""
        return f"{self.vehicles}-car accident in lane {self.lane_index} of {self.target_edge_id}"


@dataclass(frozen=True, slots=True, kw_only=True)
class RainShower(IncidentSpec):
    """Rain over the whole network: lower top speed and longer gaps."""

    kind: ClassVar[IncidentType] = IncidentType.RAIN

    def describe(self) -> str:
        """'rain'."""
        return "rain"


DEFAULT_RADIUS_M: Final = 80.0


@dataclass(frozen=True, slots=True, kw_only=True)
class LocalWeather(IncidentSpec):
    """Weather over a circle around the middle of the target road; vehicles inside drive slower."""

    speed_factor: ClassVar[float]
    radius_m: float = DEFAULT_RADIUS_M

    def __post_init__(self) -> None:
        IncidentSpec.__post_init__(self)
        if not math.isfinite(self.radius_m) or self.radius_m <= 0:
            raise DomainValidationError(f"radius_m must be > 0, got {self.radius_m}")


@dataclass(frozen=True, slots=True, kw_only=True)
class LocalRain(LocalWeather):
    """A rain shower over one area."""

    kind: ClassVar[IncidentType] = IncidentType.LOCAL_RAIN
    speed_factor: ClassVar[float] = 0.7

    def describe(self) -> str:
        """E.g. 'local rain within 80 m of eb_j3_e'."""
        return f"local rain within {self.radius_m:.0f} m of {self.target_edge_id}"


@dataclass(frozen=True, slots=True, kw_only=True)
class Smog(LocalWeather):
    """Smog over one area."""

    kind: ClassVar[IncidentType] = IncidentType.SMOG
    speed_factor: ClassVar[float] = 0.6

    def describe(self) -> str:
        """E.g. 'smog within 80 m of eb_j3_e'."""
        return f"smog within {self.radius_m:.0f} m of {self.target_edge_id}"


@dataclass(frozen=True, slots=True)
class ClearIncident:
    """A request to end an incident early (``DELETE /incidents/{id}`` in M3)."""

    incident_id: IncidentId


IncidentState = Literal["applied", "cleared"]


@dataclass(frozen=True, slots=True)
class IncidentEvent:
    """An incident started or ended (FRONTEND.md live stream ``incident`` message)."""

    time_sec: float
    incident: IncidentSpec
    state: IncidentState
