"""The TrafficSimulator interface (ARCHITECTURE.md §3) and the values that cross it.

The runner and controllers depend only on this Protocol, never on TraCI, so they can be tested with
``tests/fakes/fake_simulator.py`` and could run on another simulator.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from synchro.control.live_accidents import CrashCandidate
from synchro.domain.network_spec import NetworkSpec
from synchro.domain.value_objects import (
    CompletedTrip,
    JunctionState,
    LaneState,
    NetworkState,
    SignalAhead,
)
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
    towed: int = 0  # wrecks removed from the road in this step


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

    def read_network_state(self) -> NetworkState:
        """Occupancy and approaching platoons of every signal-to-signal link."""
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

    def vehicle_types(self) -> frozenset[str]:
        """Ids of the vehicle types this simulation knows."""
        ...

    def edge_lanes(self, edge_id: EdgeId) -> tuple[LaneId, ...]:
        """Lane ids of an edge."""
        ...

    def lane_state(self, lane_id: LaneId) -> LaneState:
        """Current permissions and speed limit of a lane."""
        ...

    def set_lane_disallowed(self, lane_id: LaneId, classes: Sequence[str]) -> None:
        """Set exactly which vehicle classes may not use a lane (restores a closed lane)."""
        ...

    def set_lane_speed(self, lane_id: LaneId, v: float) -> None:
        """Set one lane's speed limit in m/s (restores a speed restriction)."""
        ...

    def reroute_around(self, edge_id: EdgeId, share: float = 1.0, key: str = "") -> int:
        """Reroute vehicles heading for a blocked edge where an alternative exists."""
        ...

    def find_route(self, from_edge: EdgeId, to_edge: EdgeId) -> tuple[EdgeId, ...]:
        """Edges of a route between two edges, empty if there is none."""
        ...

    def add_route(self, route_id: str, edges: Sequence[EdgeId]) -> None:
        """Define a named route that ``add_vehicles`` can use."""
        ...

    def add_vehicles(self, route_id: str, n: int, vtype: str) -> tuple[VehicleId, ...]:
        """Insert ``n`` vehicles of ``vtype`` on an existing route now; return their ids."""
        ...

    def lane_length(self, lane_id: LaneId) -> float:
        """Length of a lane in metres."""
        ...

    def add_stopped_vehicle(
        self, route_id: str, vtype: str, lane_index: int, position: float
    ) -> VehicleId:
        """Put a vehicle on the route's first edge that stands at ``position`` until removed."""
        ...

    def remove_vehicle(self, vehicle_id: VehicleId) -> None:
        """Take a vehicle away; it never counts as a completed trip."""
        ...

    def set_rain(self, raining: bool) -> None:
        """Lower top speeds and lengthen gaps for every vehicle type, or restore them."""
        ...

    def route_length(self, from_edge: EdgeId, to_edge: EdgeId) -> float | None:
        """Metres of the fastest route between two edges, or None when there is none."""
        ...

    def lane_position(self, vehicle_id: VehicleId) -> float:
        """Distance of a vehicle's front along its lane."""
        ...

    def vehicle_stopped(self, vehicle_id: VehicleId) -> bool:
        """Whether the vehicle is standing at a stop."""
        ...

    def vehicle_progress(self, vehicle_id: VehicleId) -> tuple[str, float, float] | None:
        """(road, distance along its lane, speed) of a vehicle, or None when it is not on the road."""
        ...

    def vehicle_present(self, vehicle_id: VehicleId) -> bool:
        """Whether the vehicle has been inserted and is still on the road."""
        ...

    def stop_beside(
        self, vehicle_id: VehicleId, edge_id: EdgeId, position: float, lane_index: int
    ) -> None:
        """Make a vehicle pull in beside a car lane at ``position`` and wait until sent home."""
        ...

    def send_home(self, vehicle_id: VehicleId, exit_edge: EdgeId) -> None:
        """End the vehicle's stop and send it to an exit edge."""
        ...

    def crash_candidates(self) -> tuple[CrashCandidate, ...]:
        """Pairs of cars close behind one another in a lane."""
        ...

    def crash(self, follower: VehicleId, leader: VehicleId, leader_stalled: bool) -> None:
        """Bring the two together and make them a wreck that stands where it is."""
        ...

    def tow(self, vehicle_id: VehicleId) -> None:
        """Remove a crashed vehicle; it is counted as towed, not as having left the map."""
        ...

    def set_slow_zone(self, key: str, edge_id: EdgeId, radius_m: float, factor: float) -> None:
        """Slow every vehicle within ``radius_m`` of the middle of ``edge_id``, until cleared."""
        ...

    def clear_slow_zone(self, key: str) -> None:
        """End a slow zone; vehicles outside every zone drive normally again."""
        ...

    def vehicle_signal_ahead(self, vehicle_id: VehicleId) -> SignalAhead | None:
        """The next signal on the vehicle's route; None if it is not driving or has none left."""
        ...

    def vehicle_frames(self) -> tuple[VehicleFrame, ...]:
        """Positions of all vehicles for the live view."""
        ...

    def close(self) -> None:
        """Stop the simulation; safe to call more than once."""
        ...
