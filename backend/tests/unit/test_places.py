"""Offices and schools of synchro_town, their trips and the cars that stop outside them."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections import Counter

import pytest

from synchro.config import Settings
from synchro.demand_profile import PLACE_WINDOWS, minutes
from synchro.domain.enums import DemandType
from synchro.domain.network_spec import NetworkSpec, load_network
from synchro.domain.value_objects import ScenarioSpec
from synchro.sim.demand_generator import build_trips_xml, kerbside_stops


@pytest.fixture(scope="module")
def town() -> NetworkSpec:
    return load_network(Settings(_env_file=None).networks_dir, "synchro_town")


def scenario(clock: str, duration: int = 900, seed: int = 2026) -> ScenarioSpec:
    return ScenarioSpec(
        "p", "synchro_town", DemandType.RUSH_HOUR, duration, seed, start_min=minutes(clock)
    )


def test_three_offices_and_three_schools_each_on_its_own_road(town: NetworkSpec) -> None:
    assert Counter(p.type for p in town.places) == {"office": 3, "school": 3}
    assert len({p.edge for p in town.places}) == 6  # no two on the same road segment
    on_main = sorted(p.type for p in town.places if p.road == "Main Boulevard")
    assert on_main == ["office", "school"]
    assert all(p.name and p.side for p in town.places)


def place_share(town: NetworkSpec, clock: str, kind: str, arriving: bool) -> float:
    """Share of all vehicles that park at (or start from) a place of ``kind``."""
    mine = [p for p in town.places if p.type == kind]
    root = ET.fromstring(build_trips_xml(scenario(clock), town))
    # parked cars are scenery that stand in the car parks, not trips
    cars = [e for e in root if e.tag != "person" and not e.attrib["id"].startswith("parked_")]
    if arriving:
        spots = {p.id for p in mine}
        return sum(any(s.get("parkingArea") in spots for s in e.iter("stop")) for e in cars) / len(
            cars
        )
    ends = {p.depart_edge for p in mine}
    return sum("departPos" in e.attrib and e.attrib.get("from") in ends for e in cars) / len(cars)


@pytest.mark.parametrize(
    ("clock", "kind", "arriving"),
    [
        ("07:30", "school", True),
        ("08:30", "office", True),
        ("13:30", "school", False),
        ("17:30", "office", False),
    ],
)
def test_most_trips_in_a_window_go_to_or_from_that_kind_of_place(
    town: NetworkSpec, clock: str, kind: str, arriving: bool
) -> None:
    assert 0.60 <= place_share(town, clock, kind, arriving) <= 0.80


def test_trips_are_reproducible_and_other_maps_have_no_places(town: NetworkSpec) -> None:
    assert build_trips_xml(scenario("07:30"), town) == build_trips_xml(scenario("07:30"), town)
    other = load_network(Settings(_env_file=None).networks_dir, "murree_road")
    assert other.places == ()


def test_cars_stop_just_before_and_after_each_window(town: NetworkSpec) -> None:
    stops = kerbside_stops(scenario("06:50", 5400), town)  # 06:50 to 08:20
    schools = {p.id for p in town.places if p.type == "school"}
    start, end = (minutes(c) for c in PLACE_WINDOWS["school"][0])
    clocks = [
        6 * 60 + 50 + t.depart / 60 for t in stops if t.stop is not None and t.stop[0] in schools
    ]
    assert clocks and all(start - 5 <= c < start + 0.5 or end <= c < end + 5.5 for c in clocks)
    assert all(t.stop is not None and 20 <= t.stop[1] <= 60 for t in stops)
