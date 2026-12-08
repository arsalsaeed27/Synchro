"""Accidents that happen between real vehicles while a run is watched.

Every ``CHECK_SEC`` the generator may turn two vehicles that are queued close together, or one
closing on a stalled vehicle, into a wreck. The part of the map the camera shows has its own, higher
chance. Because that depends on where somebody looks, a watched run is not exactly repeatable.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from synchro.domain.incidents import Accident, IncidentSpec
from synchro.ids import EdgeId, IncidentId, VehicleId

CHECK_SEC: Final = 30
CHANCE_IN_VIEW: Final = 0.12  # per check, for a pair the camera can see
CHANCE_ELSEWHERE: Final = 0.03  # per check, for a pair out of view
MIN_GAP_SEC: Final = 180  # between two live accidents
LASTS_SEC: Final = (90, 180)
MAX_ACTIVE: Final = 2  # traffic-blocking incidents, scheduled ones included
LIVE_ID_BASE: Final = 900_000  # these accidents have no database row of their own


@dataclass(frozen=True, slots=True)
class CrashCandidate:
    """Two vehicles close behind one another in a lane (the leader may already be stalled)."""

    follower: VehicleId
    leader: VehicleId
    edge: EdgeId
    lane_index: int
    x: float
    y: float
    into_stalled: bool = False


@dataclass(frozen=True, slots=True)
class View:
    """The circle of road the camera is looking at (SUMO metres)."""

    x: float
    y: float
    radius: float

    def contains(self, x: float, y: float) -> bool:
        """Whether a point is on screen."""
        return math.hypot(x - self.x, y - self.y) <= self.radius


@dataclass(frozen=True, slots=True, kw_only=True)
class LiveCrash(Accident):
    """An accident between vehicles that were already driving."""

    follower: VehicleId = VehicleId("")
    leader: VehicleId = VehicleId("")
    into_stalled: bool = False
    in_view: bool = False


class AccidentGenerator:
    """Decides when and where the next live accident happens."""

    def __init__(self, seed: int) -> None:
        self._rng = random.Random(f"{seed}/live-accidents")
        self._count = 0
        self._last = -MIN_GAP_SEC
        self.view: View | None = None

    def decide(
        self,
        t: int,
        candidates: Sequence[CrashCandidate],
        blocking: Sequence[IncidentSpec],
    ) -> LiveCrash | None:
        """The accident to start at ``t``, if any.

        ``blocking`` are the traffic-blocking incidents running now or due while a new accident
        would still be there; with ``MAX_ACTIVE`` of them nothing more happens.
        """
        if t % CHECK_SEC or t - self._last < MIN_GAP_SEC or len(blocking) >= MAX_ACTIVE:
            return None
        busy = {i.target_edge_id for i in blocking}
        free = [c for c in candidates if c.edge not in busy]
        view = self.view
        seen = [c for c in free if view is not None and view.contains(c.x, c.y)]
        unseen = [c for c in free if c not in seen]
        for pool, chance, in_view in (
            (seen, CHANCE_IN_VIEW, True),
            (unseen, CHANCE_ELSEWHERE, False),
        ):
            if pool and self._rng.random() < chance:
                return self._crash(t, self._rng.choice(pool), in_view)
        return None

    def _crash(self, t: int, c: CrashCandidate, in_view: bool) -> LiveCrash:
        self._count += 1
        self._last = t
        return LiveCrash(
            incident_id=IncidentId(LIVE_ID_BASE + self._count),
            target_edge_id=c.edge,
            start_at_sec=t,
            duration_sec=self._rng.randint(*LASTS_SEC),
            lane_index=c.lane_index,
            follower=c.follower,
            leader=c.leader,
            into_stalled=c.into_stalled,
            in_view=in_view,
        )
