"""Reading the planned trips of generated route files (used by the demand-surge incident)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Iterable
from pathlib import Path

from synchro.demand_profile import PARKED_PREFIX
from synchro.domain.value_objects import PlannedTrip
from synchro.errors import SimulationError
from synchro.ids import EdgeId


def read_planned_trips(route_files: Iterable[Path]) -> tuple[PlannedTrip, ...]:
    """Route and vehicle type of every planned vehicle, in file order."""
    trips: list[PlannedTrip] = []
    for path in route_files:
        try:
            root = ET.parse(path).getroot()
        except (OSError, ET.ParseError) as e:
            raise SimulationError(f"Cannot read route file {path}: {e}") from e
        for vehicle in root.iter("vehicle"):
            route = vehicle.find("route")
            # parked cars are scenery: a surge must not copy them
            if route is None or vehicle.get("id", "").startswith(PARKED_PREFIX):
                continue
            edges = tuple(EdgeId(x) for x in route.get("edges", "").split())
            trips.append(PlannedTrip(edges, vehicle.get("type", "car")))
    return tuple(trips)
