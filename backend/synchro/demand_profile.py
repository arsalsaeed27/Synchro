"""Demand by time of day: the only place these hour ranges are written down.

A run starts at a clock time; vehicle arrival rates are multiplied by the level of the moment, and
signals fall back to the fixed timer while demand is low.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final

DAY_MIN: Final = 24 * 60
DEFAULT_START: Final = "08:00"


class DemandLevel(StrEnum):
    """How busy the roads are."""

    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


MULTIPLIERS: Final = {DemandLevel.HIGH: 1.0, DemandLevel.MEDIUM: 0.7, DemandLevel.LOW: 0.3}

# (from, to) in 24-hour clock; the end is excluded; a range may wrap past midnight
RANGES: Final = {
    DemandLevel.HIGH: (
        ("07:00", "09:00"),
        ("13:30", "14:30"),
        ("17:00", "19:00"),
        ("21:00", "22:30"),
    ),
    DemandLevel.MEDIUM: (("10:00", "13:00"), ("15:00", "17:00"), ("22:30", "23:00")),
    DemandLevel.LOW: (("23:00", "06:00"),),
}
UNLISTED: Final = DemandLevel.MEDIUM  # hours the table does not mention


# when people travel to and from each kind of place: (arrivals, departures)
PLACE_WINDOWS: Final = {
    "school": (("07:00", "08:00"), ("13:30", "14:30")),
    "office": (("08:00", "09:30"), ("17:00", "19:00")),
}
# share of through traffic sent to or from a place while its window is open (wagons keep their own
# routes, so about 65 % of all trips)
PLACE_SHARE: Final = 0.74


# when staff cars stand in the car park of each kind of place
PLACE_DAY: Final = {"school": ("08:00", "14:00"), "office": ("08:00", "18:00")}
PARKED_PREFIX: Final = "parked_"  # ids of standing cars: scenery, never part of the statistics


def minutes(clock: str) -> int:
    """'HH:MM' as minutes after midnight (ValueError if it is not a clock time)."""
    hours, _, mins = clock.partition(":")
    value = int(hours) * 60 + int(mins)
    if len(clock) != 5 or not 0 <= int(hours) < 24 or not 0 <= int(mins) < 60:
        raise ValueError(f"not a 24-hour clock time: {clock!r}")
    return value


def within(minute: float, start: str, end: str) -> bool:
    """Whether a minute of the day lies in [start, end), wrapping past midnight if needed."""
    first, last, now = minutes(start), minutes(end), minute % DAY_MIN
    return first <= now < last if first < last else now >= first or now < last


def level_at(minute: float) -> DemandLevel:
    """The demand level at a minute of the day."""
    for level, ranges in RANGES.items():
        if any(within(minute, start, end) for start, end in ranges):
            return level
    return UNLISTED


def multiplier_at(minute: float) -> float:
    """Factor on the preset's arrival rates at a minute of the day."""
    return MULTIPLIERS[level_at(minute)]


def low_demand_switches(start_min: int, duration_sec: int) -> tuple[tuple[int, bool], ...]:
    """(simulation second, is low) at the start and at every change during the run."""
    changes: list[tuple[int, bool]] = []
    for second in range(0, duration_sec, 60):
        low = level_at(start_min + second / 60) is DemandLevel.LOW
        if not changes or changes[-1][1] != low:
            changes.append((second, low))
    return tuple(changes)
