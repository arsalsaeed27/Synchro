"""Weather of a run: not an incident, but periods of rain or smog that slow traffic in an area."""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any, Final

from synchro.demand_profile import within


class WeatherSetting(StrEnum):
    """What a scenario asks for."""

    CLEAR = "CLEAR"
    RAIN = "RAIN"
    SMOG = "SMOG"
    RAIN_THEN_CLEAR = "RAIN_THEN_CLEAR"
    RANDOM = "RANDOM"


class WeatherKind(StrEnum):
    """What is actually falling or hanging in the air."""

    RAIN = "RAIN"
    SMOG = "SMOG"


SPEED_FACTORS: Final = {WeatherKind.RAIN: 0.7, WeatherKind.SMOG: 0.6}
SMOG_HOURS: Final = (("05:00", "09:00"), ("21:00", "23:00"))  # smog may only start here
LOCAL_RADIUS_M: Final = (60, 120)


@dataclass(frozen=True, slots=True)
class WeatherPeriod:
    """Rain or smog from one simulation second to another.

    ``edge`` places it; ``radius_m`` None means the whole network.
    """

    kind: WeatherKind
    start_sec: int
    end_sec: int
    edge: str
    radius_m: float | None = None

    def to_dict(self) -> dict[str, Any]:
        """The JSON form stored with the run."""
        return asdict(self)


def smog_may_start(minute: float) -> bool:
    """Smog forms only in the early morning and late evening."""
    return any(within(minute, start, end) for start, end in SMOG_HOURS)


def _smog_periods(start_min: int, duration_sec: int, edge: str) -> list[WeatherPeriod]:
    """Smog from the first allowed minute, lasting while the allowed hours do."""
    periods: list[WeatherPeriod] = []
    begun: int | None = None
    for second in range(0, duration_sec + 60, 60):
        allowed = second < duration_sec and smog_may_start(start_min + second / 60)
        if allowed and begun is None:
            begun = second
        elif not allowed and begun is not None:
            end = min(second, duration_sec)
            periods.append(WeatherPeriod(WeatherKind.SMOG, begun, end, edge))
            begun = None
    return periods


def _random_periods(
    start_min: int, duration_sec: int, seed: int, roads: Sequence[str]
) -> list[WeatherPeriod]:
    # SC: reproducibility — a generator seeded from a string of seed + purpose: same seed, same
    # weather, and drawing for weather never disturbs the demand's own random stream.
    rng = random.Random(f"{seed}/weather")
    periods: list[WeatherPeriod] = []
    t = rng.randint(0, duration_sec // 6)
    while t < duration_sec - 60:
        kinds = [WeatherKind.RAIN]
        if smog_may_start(start_min + t / 60):
            kinds.append(WeatherKind.SMOG)
        lasts = max(120, rng.randint(duration_sec // 8, duration_sec // 4))
        end = min(duration_sec, t + lasts)
        radius = float(rng.randint(*LOCAL_RADIUS_M))
        periods.append(WeatherPeriod(rng.choice(kinds), t, end, rng.choice(roads), radius))
        t = end + rng.randint(duration_sec // 12, duration_sec // 6)
    return periods


def plan_weather(
    setting: WeatherSetting,
    start_min: int,
    duration_sec: int,
    seed: int,
    roads: Sequence[str],
    rain_all_run: bool = False,
) -> tuple[WeatherPeriod, ...]:
    """The weather of one run; the same inputs always give the same periods."""
    places = sorted(roads)
    if not places:
        return ()
    edge = places[0]
    if rain_all_run or setting is WeatherSetting.RAIN:
        return (WeatherPeriod(WeatherKind.RAIN, 0, duration_sec, edge),)
    if setting is WeatherSetting.RAIN_THEN_CLEAR:
        return (WeatherPeriod(WeatherKind.RAIN, 0, duration_sec // 2, edge),)
    if setting is WeatherSetting.SMOG:
        return tuple(_smog_periods(start_min, duration_sec, edge))
    if setting is WeatherSetting.RANDOM:
        return tuple(_random_periods(start_min, duration_sec, seed, places))
    return ()
