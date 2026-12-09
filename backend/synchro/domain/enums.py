"""Domain enumerations (ARCHITECTURE.md §1), plus the run speed used by the runner."""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    """What a user may do."""

    ADMIN = "ADMIN"
    ANALYST = "ANALYST"
    VIEWER = "VIEWER"


class ControlMode(StrEnum):
    """Which signal controller a run uses."""

    ADAPTIVE = "ADAPTIVE"
    FIXED_TIMER = "FIXED_TIMER"


class RunStatus(StrEnum):
    """Life cycle of a simulation run."""

    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class DemandType(StrEnum):
    """Traffic demand presets (SIMULATION.md §3)."""

    ROUTINE = "ROUTINE"
    RUSH_HOUR = "RUSH_HOUR"
    SCHOOL_DISMISSAL = "SCHOOL_DISMISSAL"
    UNEVEN = "UNEVEN"


class IncidentType(StrEnum):
    """Incidents that can be scheduled or injected (SIMULATION.md §6)."""

    LANE_CLOSURE = "LANE_CLOSURE"
    ROAD_BLOCKAGE = "ROAD_BLOCKAGE"  # replaced by ROAD_WORKS; only read from old rows
    ROAD_WORKS = "ROAD_WORKS"
    DEMAND_SURGE = "DEMAND_SURGE"
    EMERGENCY_VEHICLE = "EMERGENCY_VEHICLE"
    SPEED_RESTRICTION = "SPEED_RESTRICTION"  # added in M2 (docs/design-changes.md)
    BREAKDOWN = "BREAKDOWN"
    ACCIDENT = "ACCIDENT"
    RAIN = "RAIN"
    LOCAL_RAIN = "LOCAL_RAIN"  # rain around one road only
    SMOG = "SMOG"


class Weather(StrEnum):
    """Weather of a whole run; rain can also arrive as a temporary incident."""

    CLEAR = "CLEAR"
    RAIN = "RAIN"


class DetectorType(StrEnum):
    """SUMO detector kinds: E1 induction loop, E2 lane-area detector."""

    E1 = "E1"
    E2 = "E2"


class RunSpeed(StrEnum):
    """Pacing of a run relative to real time; MAX runs as fast as SUMO can (baselines, CLI)."""

    X1 = "1x"
    X3 = "3x"
    X6 = "6x"
    MAX = "max"

    @property
    def factor(self) -> float | None:
        """Simulated seconds per wall-clock second, or None for unpaced."""
        return None if self is RunSpeed.MAX else float(self.value.removesuffix("x"))
