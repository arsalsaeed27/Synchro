"""Puts the planned weather on the road as the simulation clock moves."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from synchro.domain.weather import SPEED_FACTORS, WeatherPeriod
from synchro.ids import EdgeId
from synchro.sim.traffic_simulator import TrafficSimulator

EVERYWHERE_M: Final = 1_000_000.0


class WeatherDriver:
    """Starts and ends the slow zones of a run's weather periods."""

    def __init__(self, periods: Sequence[WeatherPeriod]) -> None:
        self._periods = tuple(periods)
        self._active: set[int] = set()

    def update(self, sim: TrafficSimulator, t: float) -> None:
        """Apply what begins at ``t`` and lift what has ended."""
        for i, period in enumerate(self._periods):
            on = period.start_sec <= t < period.end_sec
            if on and i not in self._active:
                sim.set_slow_zone(
                    f"weather-{i}",
                    EdgeId(period.edge),
                    period.radius_m or EVERYWHERE_M,
                    SPEED_FACTORS[period.kind],
                )
                self._active.add(i)
            elif not on and i in self._active:
                sim.clear_slow_zone(f"weather-{i}")
                self._active.discard(i)
