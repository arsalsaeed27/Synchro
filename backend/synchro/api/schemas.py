"""Request and response models (DTOs) of the API.

SC: immutability — every DTO is frozen: it is a snapshot that crosses a boundary, while the ORM
entities behind it stay mutable (Java: records vs JPA entities).

SC: type conversion / validation — request bodies that describe simulations are STRICT: ``"10"`` or
``true`` are refused where a number is expected, instead of being silently converted (Pydantic's
default "lax" mode would turn ``"10"`` into 10 and ``True`` into 1). ``int`` is still accepted where
a float is expected (widening). Enums accept their string value, and query strings such as
``?limit=5`` use lax conversion because HTTP query parameters are always text.
(Java: Jackson with coercion disabled, plus Bean Validation.)
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Generic, Literal, TypeVar

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    field_validator,
    model_validator,
)

from synchro.demand_profile import DEFAULT_START
from synchro.domain.enums import (
    ControlMode,
    DemandType,
    DetectorType,
    IncidentType,
    Role,
    RunSpeed,
    RunStatus,
    Weather,
)
from synchro.domain.value_objects import DEFAULT_VEHICLE_MIX
from synchro.domain.weather import WeatherKind, WeatherSetting
from synchro.security.passwords import MAX_PASSWORD_BYTES, MIN_PASSWORD_CHARS
from synchro.services.incident_rules import WEATHER_INCIDENTS

T = TypeVar("T")


class Dto(BaseModel):
    """Response model: frozen, buildable from ORM objects."""

    model_config = ConfigDict(frozen=True, from_attributes=True)


class Input(BaseModel):
    """Request model: frozen, unknown fields refused."""

    model_config = ConfigDict(frozen=True, extra="forbid")


def _example(value: dict[str, Any]) -> ConfigDict:
    return ConfigDict(frozen=True, extra="forbid", json_schema_extra={"examples": [value]})


class Page(Dto, Generic[T]):  # noqa: UP046 - pydantic needs the explicit Generic form
    """One page of a list."""

    items: list[T]
    total: int
    limit: int
    offset: int


class ErrorBody(Dto):
    """Body of every error response (ARCHITECTURE.md §5)."""

    error: str
    message: str
    run_id: int | None = None
    details: list[dict[str, Any]] | None = None


# --------------------------------------------------------------------------------- auth, users
class LoginRequest(Input):
    """Sign-in form."""

    model_config = _example({"username": "analyst", "password": "<password>"})

    username: StrictStr = Field(min_length=1, max_length=64)
    password: StrictStr = Field(min_length=1, max_length=256)


class UserOut(Dto):
    """A user without the password hash."""

    id: int
    username: str
    role: Role
    created_at: datetime


class TokenResponse(Dto):
    """A signed-in session."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class UserCreate(Input):
    """A new account."""

    model_config = _example({"username": "sana", "password": "<8+ characters>", "role": "ANALYST"})

    username: StrictStr = Field(pattern=r"^[A-Za-z0-9_.-]{3,64}$")
    password: StrictStr = Field(min_length=MIN_PASSWORD_CHARS, max_length=MAX_PASSWORD_BYTES)
    role: Role


class RoleUpdate(Input):
    """Change of role."""

    model_config = _example({"role": "VIEWER"})

    role: Role


# ----------------------------------------------------------------------------------- networks
class DetectorOut(Dto):
    """A detector."""

    sumo_detector_id: str
    type: DetectorType


class ApproachOut(Dto):
    """An arm of a junction."""

    direction: str
    lanes: int
    capacity_vph: int
    detectors: list[DetectorOut]


class SignalPhaseOut(Dto):
    """A green phase."""

    index: int
    state_string: str
    min_green_sec: int
    max_green_sec: int


class SignalPlanOut(Dto):
    """The pre-timed plan."""

    cycle_length_sec: int
    phases: list[SignalPhaseOut]


class JunctionOut(Dto):
    """A signalised junction."""

    id: int
    sumo_tls_id: str
    name: str
    approaches: list[ApproachOut]
    signal_plan: SignalPlanOut | None


class RoadLinkOut(Dto):
    """A road between two junctions."""

    from_junction_id: int
    to_junction_id: int
    sumo_edge_id: str
    length_m: float
    capacity_veh: int


class NetworkOut(Dto):
    """A network in the list: enough for a card."""

    id: int
    name: str
    title: str
    simulatable: bool
    junction_names: list[str]
    center: list[float] = Field(description="[x, y] in SUMO metres")
    bounds: list[float] = Field(description="[minX, minY, maxX, maxY] in SUMO metres")


class NetworkDetail(NetworkOut):
    """A network with its junctions and road links."""

    junctions: list[JunctionOut]
    road_links: list[RoadLinkOut]


class LaneGeometry(Dto):
    """One lane."""

    id: str
    edge: str
    shape: list[list[float]]
    width: float
    allow: list[str]
    speed: float
    name: str | None
    one_way: bool
    school_zone: bool


class JunctionGeometry(Dto):
    """A junction polygon."""

    id: str
    shape: list[list[float]]
    tls_id: str | None
    name: str | None


class SignalHead(Dto):
    """A pole and lamp head at a stop line."""

    x: float
    y: float
    angle: float
    approach: str
    link_indices: list[int]


class SignalGroup(Dto):
    """A phase: which links it makes green."""

    name: str
    approaches: list[str]
    link_indices: list[int]


class SignalGeometry(Dto):
    """A traffic light."""

    id: str
    name: str
    heads: list[SignalHead]
    phases: list[SignalGroup]


class CrossingGeometry(Dto):
    """A pedestrian crossing."""

    shape: list[list[float]]
    width: float


class BusStopGeometry(Dto):
    """A wagon / bus stop."""

    id: str
    lane: str
    start: float
    end: float
    name: str | None


class PolygonGeometry(Dto):
    """A building, park, water or parking polygon."""

    type: str
    shape: list[list[float]]
    height: float | None


class EdgeGeometry(Dto):
    """A road and the nodes it runs between."""

    id: str
    name: str | None
    from_node: str
    to_node: str


class PlaceGeometry(Dto):
    """An office or school; x/y is the kerb in front of it, angle the road's direction."""

    name: str
    type: Literal["office", "school"]
    edge: str
    road: str
    side: str
    x: float
    y: float
    angle: float


class Geometry(Dto):
    """FRONTEND.md geometry payload; coordinates are SUMO metres."""

    bounds: list[float]
    lanes: list[LaneGeometry]
    edges: list[EdgeGeometry] = Field(default_factory=list)
    places: list[PlaceGeometry] = Field(default_factory=list)
    junctions: list[JunctionGeometry]
    tls: list[SignalGeometry]
    crossings: list[CrossingGeometry]
    bus_stops: list[BusStopGeometry]
    school_zone: list[str]
    one_way: list[str]
    polygons: list[PolygonGeometry]


# ----------------------------------------------------------------------------------- scenarios
CLOCK_PATTERN = r"^([01]\d|2[0-3]):[0-5]\d$"


class IncidentIn(Input):
    """An incident to schedule (``start_at_sec``) or inject now."""

    model_config = _example(
        {
            "type": "LANE_CLOSURE",
            "target_edge_id": "eb_j2_u",
            "start_at_sec": 300,
            "duration_sec": 240,
            "lane_index": 1,
        }
    )

    type: IncidentType
    target_edge_id: StrictStr = Field(min_length=1, max_length=64)
    start_at_sec: StrictInt = Field(default=0, ge=0)
    duration_sec: StrictInt = Field(default=300, gt=0)
    severity: StrictFloat | None = Field(
        default=None,
        description="DEMAND_SURGE: multiplier; SPEED_RESTRICTION: km/h; ACCIDENT: vehicles",
    )
    lane_index: StrictInt | None = Field(
        default=None, ge=0, description="LANE_CLOSURE, BREAKDOWN, ACCIDENT"
    )

    @field_validator("type")
    @classmethod
    def _not_weather(cls, value: IncidentType) -> IncidentType:
        if value is IncidentType.ROAD_BLOCKAGE:
            raise ValueError("road closure was replaced by ROAD_WORKS")
        if value in WEATHER_INCIDENTS:
            raise ValueError("weather is a scenario setting, not an incident")
        return value


class WindowOut(Dto):
    """Traffic in one time window of a run."""

    from_sec: float
    to_sec: float
    trips: int
    waiting_sec: float | None
    travel_sec: float | None
    queue_veh: float | None


class ImpactOut(Dto):
    """The run measured before, during and after an incident."""

    started_sec: float
    ended_sec: float
    before: WindowOut
    during: WindowOut
    after: WindowOut
    added_waiting_sec: float | None


class IncidentOut(Dto):
    """A scheduled or live incident."""

    id: int
    run_id: int | None
    type: IncidentType
    target_edge_id: str
    start_at_sec: int
    duration_sec: int
    severity: float
    lane_index: int | None
    applied_at: int | None
    cleared_at: int | None
    rejected_reason: str | None
    automatic: bool = False
    impact: ImpactOut | None = None


def _must_be_on(value: bool) -> bool:
    if not value:
        raise ValueError("coordination_enabled is locked to true: the control mode decides")
    return value


# StrictBool first: Literal[True] alone would also accept the number 1
LockedOn = Annotated[StrictBool, AfterValidator(_must_be_on)]


class ScenarioCreate(Input):
    """A new scenario."""

    model_config = _example(
        {
            "name": "Evening peak on Murree Road",
            "network_id": 3,
            "demand_type": "RUSH_HOUR",
            "duration_sec": 900,
            "random_seed": 2026,
            "coordination_enabled": True,
            "vehicle_mix": dict(DEFAULT_VEHICLE_MIX),
            "incidents": [],
        }
    )

    name: StrictStr = Field(min_length=1, max_length=120)
    network_id: StrictInt
    demand_type: DemandType
    duration_sec: StrictInt = Field(default=3600, description="run length in simulated seconds")
    random_seed: StrictInt
    start_time: StrictStr = Field(
        default=DEFAULT_START, pattern=CLOCK_PATTERN, description="clock time the run begins"
    )
    weather_setting: WeatherSetting = WeatherSetting.CLEAR
    coordination_enabled: LockedOn = Field(
        default=True, description="locked: adaptive runs always coordinate, fixed runs never"
    )
    vehicle_mix: dict[str, StrictFloat] | None = Field(
        default=None, description="shares per vehicle type; must sum to 1 ± 0.001"
    )
    incidents: list[IncidentIn] = Field(default_factory=list, max_length=20)


class ScenarioUpdate(Input):
    """Fields to change (only for scenarios that have never been run)."""

    model_config = _example({"duration_sec": 1200, "random_seed": 7})

    name: StrictStr | None = Field(default=None, min_length=1, max_length=120)
    network_id: StrictInt | None = None
    demand_type: DemandType | None = None
    duration_sec: StrictInt | None = None
    random_seed: StrictInt | None = None
    coordination_enabled: LockedOn | None = None
    start_time: StrictStr | None = Field(default=None, pattern=CLOCK_PATTERN)
    weather_setting: WeatherSetting | None = None
    vehicle_mix: dict[str, StrictFloat] | None = None
    incidents: list[IncidentIn] | None = Field(default=None, max_length=20)


class ScenarioOut(Dto):
    """A stored scenario."""

    id: int
    name: str
    network_id: int
    network_name: str
    demand_type: DemandType
    duration_sec: int
    random_seed: int
    coordination_enabled: bool
    start_time: str
    weather_setting: WeatherSetting
    vehicle_mix: dict[str, float]
    incidents: list[IncidentOut]
    created_at: datetime


# ---------------------------------------------------------------------------------------- runs
class RunCreate(Input):
    """Start a run."""

    model_config = _example({"scenario_id": 1, "mode": "ADAPTIVE", "speed": "3x"})

    scenario_id: StrictInt
    mode: ControlMode
    speed: RunSpeed = RunSpeed.MAX
    auto_incidents: StrictBool = Field(
        default=False, description="add the seeded schedule of breakdowns, accidents, rain etc."
    )
    weather: Weather = Weather.CLEAR
    coordination_enabled: StrictBool | None = Field(
        default=None, description="optional; must be true for ADAPTIVE, false for FIXED_TIMER"
    )

    @model_validator(mode="after")
    def _coordination_follows_mode(self) -> RunCreate:
        locked = self.mode is ControlMode.ADAPTIVE
        if self.coordination_enabled is not None and self.coordination_enabled is not locked:
            raise ValueError(
                f"coordination_enabled is locked to {str(locked).lower()} for {self.mode.value} runs"
            )
        return self


class RunOptionsOut(Dto):
    """Server settings the run launcher shows."""

    incidents_per_hour: int = Field(description="automatic incidents per simulated hour")


class CameraView(Input):
    """The circle of road a viewer's camera shows (SUMO metres)."""

    x: float
    y: float
    radius: float = Field(gt=0, le=2000)


class RunAccepted(Dto):
    """202: the run was queued."""

    run_id: int
    status: RunStatus


class RunControl(Input):
    """Pause/resume and/or change speed."""

    model_config = _example({"paused": True})

    paused: StrictBool | None = None
    speed: RunSpeed | None = None

    @model_validator(mode="after")
    def _something_to_change(self) -> RunControl:
        if self.paused is None and self.speed is None:
            raise ValueError("give paused and/or speed")
        return self


class SummaryOut(Dto):
    """Final results (SIMULATION.md §8)."""

    avg_waiting_time_sec: float
    avg_queue_length: float
    max_queue_length: int
    avg_travel_time_sec: float
    throughput_veh: int = Field(description="completed vehicles per hour")
    vehicles_completed: int
    duration_sec: int
    vehicles_entered: int = 0
    vehicles_on_map: int = Field(default=0, description="still driving or parked at the end")
    vehicles_towed: int = 0


class WeatherPeriodOut(Dto):
    """Rain or smog between two simulation seconds; no radius means everywhere."""

    kind: WeatherKind
    start_sec: int
    end_sec: int
    edge: str
    radius_m: float | None


class ModeAt(Dto):
    """The control mode in force from a simulation second on."""

    from_sec: int
    mode: ControlMode


class RunEventOut(Dto):
    """Something recorded about a run."""

    type: str
    time_sec: int
    mode: ControlMode | None = None
    incident_id: int | None = None
    reason: str | None = None
    edge: str | None = None
    lane: int | None = None
    end_sec: int | None = None
    in_view: bool | None = None


class RunOut(Dto):
    """A run and, once completed, its summary."""

    id: int
    scenario_id: int
    scenario_name: str
    network_id: int
    network_name: str
    control_mode: ControlMode
    status: RunStatus
    speed: RunSpeed
    paused: bool
    auto_incidents: bool
    weather: Weather
    start_time: str
    weather_setting: WeatherSetting
    weather_periods: list[WeatherPeriodOut]
    mode_schedule: list[ModeAt] = Field(
        description="control mode from each simulation second (adaptive runs rest at low demand)"
    )
    events: list[RunEventOut] = Field(description="control mode switches that happened")
    sim_time_sec: int
    duration_sec: int
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    ended_at: datetime | None
    summary: SummaryOut | None


class DecisionOut(Dto):
    """A controller decision."""

    sim_time_sec: int
    junction_id: int
    action: str
    from_phase: int
    to_phase: int
    green_sec: float
    reason: str


class MetricOut(Dto):
    """A metric sample."""

    sim_time_sec: int
    junction_id: int
    queue_length: int
    avg_waiting_time_sec: float
    throughput_veh: int


# ------------------------------------------------------------------------------------- results
class ChangePct(Dto):
    """(adaptive - fixed) / fixed x 100; null when undefined."""

    waiting_time: float | None
    queue: float | None
    max_queue: float | None
    travel_time: float | None
    throughput: float | None


class ComparisonOut(Dto):
    """Adaptive versus fixed-timer, in the shape of ``compare --all --json``."""

    comparison_id: int
    scenario_id: int
    network: str
    scenario: DemandType
    adaptive_run_id: int
    baseline_run_id: int
    fixed: SummaryOut
    adaptive: SummaryOut
    change_pct: ChangePct
    incidents_differ: bool
    created_at: datetime


class BaselinePendingOut(Dto):
    """202: the counterpart run is not finished; poll again."""

    run_id: int
    status: RunStatus
    detail: str = "The comparison run is still in progress"
