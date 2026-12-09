"""Immutable value objects shared by the control layer, the runner and (later) the API.

Value objects are frozen dataclasses: once built they cannot change, so they are safe to share between
controllers and to send across process boundaries. Mapping fields are copied into read-only
``MappingProxyType`` views, so not even their contents can be changed afterwards.

``MetricSnapshot``, ``PhaseDecisionLog``, ``RunSummary`` and ``ComparisonResult`` here are the in-memory
forms of the Phase 2 entities with the same names; the SQLAlchemy entities (M3) are built from them.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from types import MappingProxyType
from typing import Any, Final, Literal, get_args

from synchro.domain.enums import DemandType
from synchro.errors import DomainValidationError
from synchro.ids import EdgeId, TlsId, VehicleId

PhaseAction = Literal["EXTEND", "SWITCH", "HOLD"]
PHASE_ACTIONS: Final[frozenset[str]] = frozenset(get_args(PhaseAction))

# SC: types of variables — module constant marked Final (Java: public static final).
DEFAULT_VEHICLE_MIX: Final[Mapping[str, float]] = MappingProxyType(
    {"car": 0.55, "motorcycle": 0.30, "rickshaw": 0.06, "wagon": 0.04, "bus": 0.03, "truck": 0.02}
)
VEHICLE_MIX_TOLERANCE: Final = 0.001


def _require_int(owner: str, name: str, value: object, minimum: int = 0) -> None:
    # SC: casting rules — bool is a subclass of int in Python, so reject it explicitly.
    if isinstance(value, bool) or not isinstance(value, int):
        raise DomainValidationError(f"{owner}.{name} must be an int, got {value!r}")
    if value < minimum:
        raise DomainValidationError(f"{owner}.{name} must be >= {minimum}, got {value}")


def _freeze(mapping: Mapping[str, Any]) -> MappingProxyType[str, Any]:
    # SC: defensive copy — dict(...) copies the caller's mapping; later changes to the caller's
    # dict cannot reach the value object (Java: new HashMap<>(m) wrapped in unmodifiableMap).
    return MappingProxyType(dict(mapping))


class _Picklable:
    """Lets frozen value objects with MappingProxyType fields cross process boundaries.

    ``mappingproxy`` itself cannot be pickled, so pickling rebuilds the object from plain dicts.
    """

    __slots__ = ()

    def __reduce__(self) -> tuple[Any, tuple[Any, ...]]:
        args = tuple(
            dict(v) if isinstance(v, MappingProxyType) else v
            for v in (getattr(self, f.name) for f in fields(self))  # type: ignore[arg-type]
        )
        return type(self), args


# SC: immutability — frozen dataclass; assigning a field raises dataclasses.FrozenInstanceError
# (Java equivalent: a final class with private final fields and no setters, or a record).
@dataclass(frozen=True, slots=True)
class TimingLimits:
    """Signal timing limits (seconds) that every controller decision must respect.

    The single source of these numbers; ``Settings.timing`` holds the active instance.
    """

    min_green: int = 10
    max_green: int = 60
    yellow: int = 3
    all_red: int = 2
    decision_interval: int = 5
    extend_step: int = 5
    ped_max_wait: int = 60  # a pedestrian waiting this long must be served (SafetyGuard)
    preempt_extension: int = 30  # an emergency green may exceed max_green by this much
    ped_clearance: int = 8  # yellow + all-red when an emergency cuts a pedestrian phase

    def __post_init__(self) -> None:
        for f in fields(self):
            _require_int("TimingLimits", f.name, getattr(self, f.name), minimum=1)
        if self.min_green > self.max_green:
            raise DomainValidationError(
                f"TimingLimits.min_green ({self.min_green}) must not exceed "
                f"max_green ({self.max_green})"
            )
        floor = self.yellow + self.all_red + self.min_green + self.decision_interval
        if self.ped_max_wait < floor:
            raise DomainValidationError(
                f"TimingLimits.ped_max_wait ({self.ped_max_wait}) must be at least {floor} s "
                "(clearance + min green + one decision interval), or it cannot be honoured"
            )

    @property
    def clearance(self) -> int:
        """Seconds of yellow plus all-red that pad every phase switch."""
        return self.yellow + self.all_red


@dataclass(frozen=True, slots=True)
class ScoreWeights:
    """Weights of the adaptive phase score (SIMULATION.md §4 step 4); tuned in M2."""

    queue: float = 1.0
    wait: float = 0.5
    arrivals: float = 0.8

    def __post_init__(self) -> None:
        for f in fields(self):
            value = getattr(self, f.name)
            if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
                raise DomainValidationError(f"ScoreWeights.{f.name} must be >= 0, got {value!r}")


@dataclass(frozen=True, slots=True)
class JunctionState(_Picklable):
    """What a controller sees of one signalised junction at a decision point.

    ``queues``/``waits``/``arrivals`` are keyed by approach id (compass letter, "P" = pedestrians):
    halting vehicles on the E2 detectors, their mean waiting time (s), and E1 arrivals since the
    previous decision. ``current_phase`` is the logical phase index (0 .. phase_count - 1).
    """

    tls_id: TlsId
    queues: Mapping[str, int]
    waits: Mapping[str, float]
    arrivals: Mapping[str, int]
    current_phase: int
    elapsed_green_sec: float
    phase_count: int
    walk_phase: int | None = None  # logical phase that serves the pedestrian crossing
    walk_wait_sec: float = 0.0  # longest time any pedestrian has been waiting at the crossing

    def __post_init__(self) -> None:
        object.__setattr__(self, "queues", _freeze(self.queues))
        object.__setattr__(self, "waits", _freeze(self.waits))
        object.__setattr__(self, "arrivals", _freeze(self.arrivals))
        _require_int("JunctionState", "phase_count", self.phase_count, minimum=1)
        _require_int("JunctionState", "current_phase", self.current_phase)
        if self.current_phase >= self.phase_count:
            raise DomainValidationError(
                f"JunctionState.current_phase {self.current_phase} out of range "
                f"(phase_count {self.phase_count})"
            )
        for name in ("elapsed_green_sec", "walk_wait_sec"):
            value = getattr(self, name)
            if not math.isfinite(value) or value < 0:
                raise DomainValidationError(f"JunctionState.{name} must be >= 0, got {value}")
        if self.walk_phase is not None:
            _require_int("JunctionState", "walk_phase", self.walk_phase)
            if self.walk_phase >= self.phase_count:
                raise DomainValidationError(f"JunctionState.walk_phase {self.walk_phase} invalid")


@dataclass(frozen=True, slots=True)
class PhaseCommand:
    """A controller decision for one junction.

    ``duration_sec`` is the green granted: the extension for EXTEND/HOLD, the initial green of the
    target phase for SWITCH. ``yellow_sec``/``all_red_sec`` are the clearance the runner must show
    before the new green; SafetyGuard sets them on every SWITCH (Phase 2 change, see
    docs/design-changes.md). ``emergency`` marks a pre-emption command: it may cut min green and
    exceed max green within limits, but never skips clearance.
    """

    action: PhaseAction
    target_phase: int
    duration_sec: int
    reason: str
    yellow_sec: int = 0
    all_red_sec: int = 0
    emergency: bool = False

    def __post_init__(self) -> None:
        if self.action not in PHASE_ACTIONS:
            raise DomainValidationError(f"PhaseCommand.action must be one of {PHASE_ACTIONS}")
        for name in ("target_phase", "duration_sec", "yellow_sec", "all_red_sec"):
            _require_int("PhaseCommand", name, getattr(self, name))
        if not self.reason.strip():
            raise DomainValidationError("PhaseCommand.reason must explain the decision")


@dataclass(frozen=True, slots=True)
class Platoon:
    """A group of vehicles that will reach a stop line soon."""

    size: int
    eta_sec: float


@dataclass(frozen=True, slots=True)
class NetworkState(_Picklable):
    """Network-wide view for coordination.

    ``link_occupancy``: vehicles / capacity (0..1+) per link id. ``platoons``: the platoon about to
    arrive at the downstream stop line of a link, if any. ``time_sec``: when it was measured.
    """

    link_occupancy: Mapping[str, float] = field(default_factory=dict)
    platoons: Mapping[str, Platoon] = field(default_factory=dict)
    time_sec: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "link_occupancy", _freeze(self.link_occupancy))
        object.__setattr__(self, "platoons", _freeze(self.platoons))


@dataclass(frozen=True, slots=True)
class ScenarioSpec(_Picklable):
    """The inputs of a scenario that the simulation needs (the Scenario entity without DB fields)."""

    name: str
    network: str
    demand_type: DemandType
    duration_sec: int
    random_seed: int
    vehicle_mix: Mapping[str, float] = DEFAULT_VEHICLE_MIX
    coordination_enabled: bool = False
    start_min: int = 480  # clock time the run begins, minutes after midnight (08:00)

    def __post_init__(self) -> None:
        object.__setattr__(self, "vehicle_mix", _freeze(self.vehicle_mix))
        _require_int("ScenarioSpec", "duration_sec", self.duration_sec, minimum=1)
        _require_int("ScenarioSpec", "random_seed", self.random_seed)
        unknown = set(self.vehicle_mix) - set(DEFAULT_VEHICLE_MIX)
        if unknown:
            raise DomainValidationError(f"vehicle_mix has unknown vehicle types {sorted(unknown)}")
        for vtype, share in self.vehicle_mix.items():
            if isinstance(share, bool) or not isinstance(share, int | float) or share < 0:
                raise DomainValidationError(f"vehicle_mix[{vtype!r}] must be >= 0, got {share!r}")
        total = math.fsum(self.vehicle_mix.values())
        if abs(total - 1.0) > VEHICLE_MIX_TOLERANCE:
            raise DomainValidationError(
                f"vehicle_mix shares must sum to 1 ± {VEHICLE_MIX_TOLERANCE}, got {total:.4f}"
            )


@dataclass(frozen=True, slots=True)
class PlannedTrip:
    """Route and vehicle type of one planned vehicle."""

    edges: tuple[EdgeId, ...]
    vtype: str


@dataclass(frozen=True, slots=True)
class SignalAhead:
    """The next signal a vehicle is driving towards."""

    tls_id: TlsId
    link_index: int
    distance_m: float


@dataclass(frozen=True, slots=True)
class EmergencyAlert:
    """An emergency vehicle close to a junction."""

    vehicle_id: VehicleId
    approach: str
    distance_m: float


@dataclass(frozen=True, slots=True)
class LaneState:
    """The changeable properties of a lane, captured so an incident can be undone exactly."""

    disallowed: tuple[str, ...]  # vehicle classes that may not use the lane
    max_speed: float  # m/s

    def __post_init__(self) -> None:
        # SC: defensive copy — a list passed in is copied into an immutable tuple.
        object.__setattr__(self, "disallowed", tuple(self.disallowed))


@dataclass(frozen=True, slots=True)
class CompletedTrip:
    """A vehicle that reached its destination."""

    vehicle_id: VehicleId
    depart_sec: float
    arrival_sec: float
    waiting_sec: float  # accumulated waiting over the whole trip

    @property
    def travel_time_sec(self) -> float:
        """Arrival minus departure."""
        return self.arrival_sec - self.depart_sec


@dataclass(frozen=True, slots=True)
class MetricSnapshot:
    """Per-junction metrics sampled every 10 sim-seconds (SIMULATION.md §8)."""

    sim_time_sec: int
    tls_id: TlsId
    queue_length: int
    avg_waiting_time_sec: float
    throughput_veh: int  # vehicles counted by the E1 loops since the previous snapshot


@dataclass(frozen=True, slots=True)
class PhaseDecisionLog:
    """Audit trail of one controller decision."""

    sim_time_sec: int
    tls_id: TlsId
    action: PhaseAction
    from_phase: int
    to_phase: int
    green_sec: float  # how long ``from_phase`` had been green when the decision was taken
    reason: str


@dataclass(frozen=True, slots=True)
class RunSummary:
    """Run-level results (SIMULATION.md §8)."""

    avg_waiting_time_sec: float  # per completed vehicle, accumulated waiting at arrival
    avg_queue_length: float
    max_queue_length: int
    avg_travel_time_sec: float
    throughput_veh: int  # completed vehicles per hour
    vehicles_completed: int
    duration_sec: int
    # every vehicle that entered has either left through an exit or is still on the map
    vehicles_entered: int = 0
    vehicles_on_map: int = 0
    vehicles_towed: int = 0  # wrecks of live accidents


@dataclass(frozen=True, slots=True)
class ComparisonResult:
    """Adaptive vs fixed-timer on the same scenario and seed: % change = (adaptive - fixed) / fixed."""

    waiting_time_change_pct: float
    queue_change_pct: float
    travel_time_change_pct: float
    throughput_change_pct: float

    @staticmethod
    def percent_change(adaptive: float, fixed: float) -> float:
        """``(adaptive - fixed) / fixed * 100``; 0 when both are 0, inf when only fixed is 0."""
        if fixed == 0:
            return 0.0 if adaptive == 0 else math.inf
        return (adaptive - fixed) / fixed * 100.0

    @classmethod
    def of(cls, adaptive: RunSummary, fixed: RunSummary) -> ComparisonResult:
        """Compare two run summaries."""
        pc = cls.percent_change
        return cls(
            waiting_time_change_pct=pc(adaptive.avg_waiting_time_sec, fixed.avg_waiting_time_sec),
            queue_change_pct=pc(adaptive.avg_queue_length, fixed.avg_queue_length),
            travel_time_change_pct=pc(adaptive.avg_travel_time_sec, fixed.avg_travel_time_sec),
            throughput_change_pct=pc(adaptive.throughput_veh, fixed.throughput_veh),
        )
