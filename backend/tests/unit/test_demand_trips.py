"""Trip generation (pure Python part of DemandGenerator) on the committed network metadata."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections import Counter
from typing import Any

import pytest

from synchro.config import Settings
from synchro.domain.enums import DemandType
from synchro.domain.network_spec import NetworkSpec, load_network
from synchro.domain.value_objects import ScenarioSpec
from synchro.sim.demand_generator import PRESETS, build_trips_xml, mix_tag


@pytest.fixture(scope="module")
def town() -> NetworkSpec:
    return load_network(Settings(_env_file=None).networks_dir, "synchro_town")


@pytest.fixture(scope="module")
def demo() -> NetworkSpec:
    return load_network(Settings(_env_file=None).networks_dir, "demo_junction")


def scenario(demand: DemandType = DemandType.ROUTINE, **kw: Any) -> ScenarioSpec:
    base: dict[str, Any] = {
        "name": "t",
        "network": "synchro_town",
        "demand_type": demand,
        "duration_sec": 3600,
        "random_seed": 2026,
    }
    base.update(kw)
    return ScenarioSpec(**base)


def trips(xml: str) -> list[ET.Element]:
    """Every vehicle: destination trips, and turn-choice vehicles with ``from``/``to`` filled in."""
    root = ET.fromstring(xml)
    vehicles = list(root.iter("vehicle"))
    for vehicle in vehicles:
        route = vehicle.find("route")
        assert route is not None
        edges = route.attrib["edges"].split()
        vehicle.attrib.update({"from": edges[0], "to": edges[-1]})
    return list(root.iter("trip")) + vehicles


def test_same_inputs_give_identical_trips(town: NetworkSpec) -> None:
    assert build_trips_xml(scenario(), town) == build_trips_xml(scenario(), town)


def test_different_seed_gives_different_trips(town: NetworkSpec) -> None:
    assert build_trips_xml(scenario(), town) != build_trips_xml(scenario(random_seed=7), town)


@pytest.mark.parametrize("demand", list(DemandType))
def test_rates_match_preset(demo: NetworkSpec, demand: DemandType) -> None:
    """At full demand (07:00-09:00) the counts per origin are close to the preset rate."""
    spec = scenario(demand, network="demo_junction", duration_sec=2 * 3600, start_min=7 * 60)
    xml = build_trips_xml(spec, demo)
    by_origin = Counter(t.attrib["from"] for t in trips(xml))
    rates = PRESETS[demand]
    expected = {"w_in": rates.main_eb, "e_in": rates.main_wb, "n_in": rates.side}
    for edge, per_hour in expected.items():
        assert by_origin[edge] / 2 == pytest.approx(per_hour, rel=0.15)


def test_rush_hour_is_heavier_towards_saddar(demo: NetworkSpec) -> None:
    xml = build_trips_xml(scenario(DemandType.RUSH_HOUR, network="demo_junction"), demo)
    by_origin = Counter(t.attrib["from"] for t in trips(xml))
    assert by_origin["e_in"] > by_origin["w_in"]  # westbound (towards Saddar) dominates


def test_no_trip_returns_to_its_origin(demo: NetworkSpec) -> None:
    node_of_origin = {str(o.edge): o.node for o in demo.origins}
    node_of_sink = {str(s.edge): s.node for s in demo.sinks}
    for t in trips(build_trips_xml(scenario(network="demo_junction"), demo)):
        assert node_of_origin[t.attrib["from"]] != node_of_sink[t.attrib["to"]]


def test_vehicle_mix_is_respected(town: NetworkSpec) -> None:
    mix = {"car": 0.5, "motorcycle": 0.5}
    counts = Counter(
        t.attrib["type"] for t in trips(build_trips_xml(scenario(vehicle_mix=mix), town))
    )
    assert set(counts) == {"car", "motorcycle"}
    assert counts["car"] / sum(counts.values()) == pytest.approx(0.5, abs=0.05)


def test_wagons_stop_at_a_wagon_stop(town: NetworkSpec) -> None:
    wagons = [t for t in trips(build_trips_xml(scenario(), town)) if t.attrib["type"] == "wagon"]
    assert wagons
    stops = {s.id: s for s in town.wagon_stops}
    for w in wagons:
        stop = w.find("stop")
        assert stop is not None
        ws = stops[stop.attrib["busStop"]]
        assert (w.attrib["from"], w.attrib["to"]) == (ws.route_from, ws.route_to)
        assert 20 <= int(stop.attrib["duration"]) <= 40


def test_school_dismissal_adds_surge_and_pedestrians(town: NetworkSpec) -> None:
    routine = build_trips_xml(scenario(), town)
    school = build_trips_xml(scenario(DemandType.SCHOOL_DISMISSAL), town)
    persons = list(ET.fromstring(school).iter("person"))
    assert ET.fromstring(routine).find("person") is None
    assert 60 <= len(persons) <= 150  # ~400/h for 15 min
    departs = [float(p.attrib["depart"]) for p in persons]
    assert 900 <= min(departs) and max(departs) < 1800  # window starts at 25 % of 3600 s

    def school_trips(xml: str) -> int:
        return sum(1 for t in trips(xml) if t.attrib["from"] == "j2s_in")

    assert school_trips(school) > school_trips(routine) + 60


def test_departures_are_sorted(town: NetworkSpec) -> None:
    root = ET.fromstring(build_trips_xml(scenario(DemandType.SCHOOL_DISMISSAL), town))
    departs = [float(e.attrib["depart"]) for e in root]
    assert departs == sorted(departs)


def test_mix_tag_is_stable() -> None:
    assert mix_tag(scenario()) == mix_tag(scenario())
    assert mix_tag(scenario()) != mix_tag(scenario(vehicle_mix={"car": 1.0}))
