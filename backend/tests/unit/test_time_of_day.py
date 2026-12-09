"""Demand by hour, the quiet-hours fixed timer and the weather rules."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from synchro.config import Settings
from synchro.control.adaptive_controller import AdaptiveController
from synchro.control.controller_factory import ControllerFactory
from synchro.control.fixed_timer_controller import FixedTimerController
from synchro.demand_profile import (
    DemandLevel,
    level_at,
    low_demand_switches,
    minutes,
    multiplier_at,
)
from synchro.domain.enums import ControlMode, DemandType
from synchro.domain.network_spec import load_network
from synchro.domain.value_objects import ScenarioSpec
from synchro.domain.weather import (
    WeatherKind,
    WeatherSetting,
    plan_weather,
    smog_may_start,
)
from synchro.ids import RunId
from synchro.runtime.simulation_runner import RunRequest, SimulationRunner
from synchro.sim.demand_generator import build_trips_xml
from tests.fakes.fake_simulator import FakeSimulator

ROADS = ("eb_j3_e", "wb_e_j3")


def test_demand_is_high_in_the_morning_and_low_at_night_across_midnight() -> None:
    assert level_at(minutes("08:00")) is DemandLevel.HIGH
    for clock in ("23:00", "23:59", "00:00", "03:00", "05:59"):
        assert level_at(minutes(clock)) is DemandLevel.LOW, clock
    assert level_at(minutes("06:00")) is not DemandLevel.LOW
    assert level_at(minutes("12:00")) is DemandLevel.MEDIUM
    assert (multiplier_at(480), multiplier_at(180)) == (1.0, 0.3)
    assert low_demand_switches(minutes("22:50"), 1200) == ((0, False), (600, True))


def test_the_hour_changes_how_many_vehicles_arrive() -> None:
    network = load_network(Settings(_env_file=None).networks_dir, "demo_junction")

    def arrivals(clock: str) -> int:
        spec = ScenarioSpec(
            "t", "demo_junction", DemandType.ROUTINE, 3600, 1, start_min=minutes(clock)
        )
        return build_trips_xml(spec, network).count("<trip ")

    assert arrivals("02:00") == pytest.approx(0.3 * arrivals("08:00"), rel=0.15)


@pytest.mark.parametrize(
    ("clock", "expected"), [("03:00", FixedTimerController), ("07:00", AdaptiveController)]
)
def test_controller_follows_the_hour(clock: str, expected: type) -> None:
    network = load_network(Settings(_env_file=None).networks_dir, "demo_junction")
    settings = Settings(_env_file=None)
    spec = ScenarioSpec("t", "demo_junction", DemandType.ROUTINE, 60, 1, start_min=minutes(clock))
    runner = SimulationRunner(
        RunRequest(RunId(1), spec, ControlMode.ADAPTIVE),
        network,
        [],
        FakeSimulator(),
        ControllerFactory.from_settings(settings),
        settings.timing,
    )
    seen: list[Sequence[type]] = []
    original = runner._follow_demand

    def spy(t: float) -> None:
        original(t)
        seen.append([type(c) for c in runner.controllers])

    runner._follow_demand = spy  # type: ignore[method-assign]
    runner.execute()
    assert seen and set(seen[-1]) == {expected}


def test_smog_never_starts_at_noon_but_rain_can() -> None:
    noon = minutes("12:00")
    assert not smog_may_start(noon)
    assert plan_weather(WeatherSetting.SMOG, noon, 3600, 1, ROADS) == ()
    random_kinds = [
        p.kind
        for seed in range(30)
        for p in plan_weather(WeatherSetting.RANDOM, noon, 3600, seed, ROADS)
    ]
    assert WeatherKind.RAIN in random_kinds and WeatherKind.SMOG not in random_kinds
    assert plan_weather(WeatherSetting.RAIN, noon, 3600, 1, ROADS)[0].start_sec == 0


@pytest.mark.parametrize("start", ["04:30", "08:30", "20:30", "22:30"])
def test_random_smog_only_starts_in_its_hours(start: str) -> None:
    for seed in range(40):
        for p in plan_weather(WeatherSetting.RANDOM, minutes(start), 5400, seed, ROADS):
            if p.kind is WeatherKind.SMOG:
                assert smog_may_start(minutes(start) + p.start_sec / 60)


def test_weather_is_seeded() -> None:
    def plan(seed: int) -> object:
        return plan_weather(WeatherSetting.RANDOM, 480, 3600, seed, ROADS)

    assert plan(5) == plan(5) != plan(6)
