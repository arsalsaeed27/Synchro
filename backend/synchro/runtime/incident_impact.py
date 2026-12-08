"""What an incident did to traffic: the same run measured before, during and after it.

Waiting and travel time are means over the trips that *finished* in each window, so a trip that was
delayed near the end of an incident shows up in "after". Queue is the mean network-wide queue.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any, Final

from synchro.ids import IncidentId

# the before/after windows are as long as the incident, within these bounds
MIN_WINDOW_SEC: Final = 120.0
MAX_WINDOW_SEC: Final = 300.0


@dataclass(frozen=True, slots=True)
class TripSample:
    """One finished trip."""

    arrival_sec: float
    waiting_sec: float
    travel_sec: float


@dataclass(frozen=True, slots=True)
class WindowStats:
    """Traffic in one time window; None where nothing was measured."""

    from_sec: float
    to_sec: float
    trips: int
    waiting_sec: float | None
    travel_sec: float | None
    queue_veh: float | None


@dataclass(frozen=True, slots=True)
class IncidentImpact:
    """Before / during / after one incident."""

    incident_id: IncidentId
    started_sec: float
    ended_sec: float
    before: WindowStats
    during: WindowStats
    after: WindowStats

    @property
    def added_waiting_sec(self) -> float | None:
        """Mean wait during the incident minus the mean wait before it."""
        if self.during.waiting_sec is None or self.before.waiting_sec is None:
            return None
        return round(self.during.waiting_sec - self.before.waiting_sec, 2)

    def to_dict(self) -> dict[str, Any]:
        """The JSON form stored with the incident."""
        return {
            "started_sec": self.started_sec,
            "ended_sec": self.ended_sec,
            "before": asdict(self.before),
            "during": asdict(self.during),
            "after": asdict(self.after),
            "added_waiting_sec": self.added_waiting_sec,
        }


def _mean(values: Sequence[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def window(
    trips: Sequence[TripSample], queues: Sequence[tuple[float, int]], start: float, end: float
) -> WindowStats:
    """Measure the half-open window [start, end)."""
    inside = [t for t in trips if start <= t.arrival_sec < end]
    return WindowStats(
        start,
        end,
        len(inside),
        _mean([t.waiting_sec for t in inside]),
        _mean([t.travel_sec for t in inside]),
        _mean([float(q) for at, q in queues if start <= at < end]),
    )


def impact_of(
    incident_id: IncidentId,
    started: float,
    ended: float,
    trips: Sequence[TripSample],
    queues: Sequence[tuple[float, int]],
) -> IncidentImpact:
    """The impact of an incident that lasted from ``started`` to ``ended``."""
    span = min(MAX_WINDOW_SEC, max(MIN_WINDOW_SEC, ended - started))
    return IncidentImpact(
        incident_id,
        started,
        ended,
        before=window(trips, queues, max(0.0, started - span), started),
        during=window(trips, queues, started, ended),
        after=window(trips, queues, ended, ended + span),
    )
