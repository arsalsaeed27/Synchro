"""The TrafficSimulator interface (ARCHITECTURE.md §3) and the values that cross it.

The runner and controllers depend only on this Protocol, never on TraCI, so they can be tested with
``tests/fakes/fake_simulator.py`` and could run on another simulator.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from synchro.domain.network_spec import NetworkSpec
from synchro.domain.value_objects import CompletedTrip, JunctionState
from synchro.ids import EdgeId, LaneId, TlsId, VehicleId


@dataclass(frozen=True, slots=True)
class SimulationConfig:
    """Everything needed to start one simulation."""

    network: NetworkSpec
    route_files: tuple[Path, ...]
    seed: int
    end_time_sec: int
    gui: bool = False
    log_dir: Path | None = None  # SUMO's own message/error log goes here when set
    worker_index: int = 0  # selects the TraCI port: base port + worker index


@dataclass(frozen=True, slots=True)
class StepReport:
    """What happened in one simulation step."""

    time_sec: float
    completed: tuple[CompletedTrip, ...]
    departed: int
    running: int


@dataclass(frozen=True, slots=True)
class VehicleFrame:
    """One vehicle in the live stream (FRONTEND.md: [id, x, y, angleDeg, type, speed, braking])."""

    vehicle_id: VehicleId
    x: float
    y: float
    angle_deg: float
    vtype: str
    speed: float
    braking: bool


# SC: interfaces — a Protocol is structural: any class with these methods IS a TrafficSimulator,
# no inheritance needed (Java needs an explicit "implements TrafficSimulator").
@runtime_checkable
class TrafficSimulator(Protocol):
    """Operations the simulation runner needs from a traffic simulator."""

    def start(self, cfg: SimulationConfig) -> None:
        """Launch the simulation and take control of every signal in ``cfg.network``."""
        ...

    def step(self) -> StepReport:
        """Advance one simulation step."""
        ...

    def read_junction_state(self, tls_id: TlsId) -> JunctionState:
        """Current detector readings and signal status; arrivals count since the previous read."""
        ...

    def set_phase(self, tls_id: TlsId, index: int) -> None:
        """Show SUMO program phase ``index`` and hold it until the next ``set_phase``."""
        ...

    def close_lane(self, lane_id: LaneId) -> None:
        """Forbid all vehicle classes on a lane (incidents)."""
        ...

    def set_edge_speed(self, edge_id: EdgeId, v: float) -> None:
        """Change the speed limit of an edge in m/s (incidents)."""
        ...

    def add_vehicles(self, route_id: str, n: int, vtype: str) -> None:
        """Insert ``n`` vehicles of ``vtype`` on an existing route now (incidents)."""
        ...

    def vehicle_frames(self) -> tuple[VehicleFrame, ...]:
        """Positions of all vehicles for the live view."""
        ...

    def close(self) -> None:
        """Stop the simulation; safe to call more than once."""
        ...
