"""NetworkChanges: every change an incident makes to the network, with its exact undo.

Used as a context manager while an incident is being applied: if anything fails half-way, what was
already changed is put back before the error leaves the block. Later, ``rollback`` ends the incident.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from functools import partial
from types import TracebackType

from synchro.errors import ConflictError, SimulationError, SynchroError
from synchro.ids import EdgeId, IncidentId, LaneId, VehicleId
from synchro.sim.traffic_simulator import TrafficSimulator

log = logging.getLogger(__name__)

# (lane, attribute) -> incident currently holding it
Claims = dict[tuple[LaneId, str], IncidentId]
ACCESS = "access"
SPEED = "speed"
WEATHER = "weather"


class NetworkChanges:
    """An undo stack for one incident."""

    def __init__(self, sim: TrafficSimulator, claims: Claims, owner: IncidentId) -> None:
        self._sim = sim
        self._claims = claims
        self._owner = owner
        self._undo: list[Callable[[], None]] = []
        self._held: list[tuple[LaneId, str]] = []

    def close_lane(self, lane: LaneId) -> None:
        """Close a lane, remembering which classes were forbidden before."""
        self._claim(lane, ACCESS)
        before = self._sim.lane_state(lane)
        # register the undo BEFORE changing: if the change itself fails part-way, it is still undone
        self._undo.append(partial(self._sim.set_lane_disallowed, lane, before.disallowed))
        self._sim.close_lane(lane)

    def limit_speed(self, lane: LaneId, max_speed: float) -> None:
        """Lower a lane's speed limit (never raise it), remembering the old one."""
        self._claim(lane, SPEED)
        before = self._sim.lane_state(lane)
        self._undo.append(partial(self._sim.set_lane_speed, lane, before.max_speed))
        self._sim.set_lane_speed(lane, min(before.max_speed, max_speed))

    def stop_vehicle(self, route_id: str, vtype: str, lane_index: int, position: float) -> None:
        """Stand a vehicle on the road; undoing removes it."""
        vehicle = self._sim.add_stopped_vehicle(route_id, vtype, lane_index, position)
        self._undo.append(partial(self._sim.remove_vehicle, vehicle))

    def slow_zone(self, edge_id: EdgeId, radius_m: float, factor: float) -> None:
        """Slow traffic around a road; undoing ends it."""
        key = f"incident-{self._owner}"
        self._undo.append(partial(self._sim.clear_slow_zone, key))
        self._sim.set_slow_zone(key, edge_id, radius_m, factor)

    def wreck(self, follower: VehicleId, leader: VehicleId, leader_stalled: bool) -> None:
        """Crash two vehicles; undoing tows the wreck away."""
        for vehicle in [follower] if leader_stalled else [follower, leader]:
            self._undo.append(partial(self._sim.tow, vehicle))
        self._sim.crash(follower, leader, leader_stalled)

    def claim_lane(self, lane: LaneId) -> None:
        """Reserve a lane's access without closing it (a wreck stands in it)."""
        self._claim(lane, ACCESS)

    def rain(self, key: LaneId) -> None:
        """Make it rain; ``key`` stops two showers from undoing each other."""
        self._claim(key, WEATHER)
        self._undo.append(partial(self._sim.set_rain, False))
        self._sim.set_rain(True)

    def _claim(self, lane: LaneId, attribute: str) -> None:
        # Two incidents on the same attribute of a lane could not both be undone correctly in any
        # order (the second would remember the first one's value as "original"), so refuse it.
        holder = self._claims.get((lane, attribute))
        if holder is not None:
            # SC: exception handling — a specific class from the hierarchy (409 in the API).
            raise ConflictError(f"Lane {lane} {attribute} is already changed by incident {holder}")
        self._claims[(lane, attribute)] = self._owner
        self._held.append((lane, attribute))

    def rollback(self) -> None:
        """Undo every change, newest first. All undos are attempted even if one fails."""
        failures: list[SynchroError] = []
        try:
            while self._undo:
                undo = self._undo.pop()
                try:
                    undo()
                except SynchroError as e:
                    log.error("could not undo a change of incident %s: %s", self._owner, e)
                    failures.append(e)
        finally:
            # SC: exception handling — try/finally: the claims are released whatever happens.
            for key in self._held:
                self._claims.pop(key, None)
            self._held.clear()
        if failures:
            # SC: exception handling — chaining with "raise ... from" keeps the original cause
            # in the traceback (Java: new X(message, cause)).
            raise SimulationError(
                f"incident {self._owner}: {len(failures)} change(s) could not be undone"
            ) from failures[0]

    # SC: context manager — __exit__ restores the network when applying fails (Java:
    # try-with-resources, closing only on failure).
    def __enter__(self) -> NetworkChanges:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if exc_type is not None:
            self.rollback()
