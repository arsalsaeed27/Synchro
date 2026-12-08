"""Turns a network's main road into the scheduler's input and its output into incident data."""

from __future__ import annotations

from synchro.control.incident_scheduler import (
    DEFAULT_PER_HOUR,
    MainEdge,
    plan_incidents,
)
from synchro.domain.network_spec import NetworkSpec
from synchro.domain.value_objects import ScenarioSpec
from synchro.domain.weather import WeatherPeriod, WeatherSetting, plan_weather
from synchro.services.incident_rules import IncidentData
from synchro.sim.network_facts import NetworkFacts, network_facts


def main_road(network: NetworkSpec, facts: NetworkFacts) -> tuple[MainEdge, ...]:
    """Edges on the way from each main entrance to the matching main exit."""
    edges: set[str] = set()
    for origin_role, sink_role in (("main_eb", "main_e"), ("main_wb", "main_w")):
        for origin in (o for o in network.origins if o.role == origin_role):
            for sink in (s for s in network.sinks if s.role == sink_role):
                edges.update(facts.path(origin.edge, sink.edge))
    return tuple(MainEdge(e, facts.car_lanes(e), facts.length(e)) for e in sorted(edges))


def automatic_incidents(
    network: NetworkSpec,
    seed: int,
    duration_sec: int,
    auto: bool,
    per_hour: int = DEFAULT_PER_HOUR,
) -> tuple[IncidentData, ...]:
    """The seeded incident schedule of a run, if it asked for one."""
    if not auto:
        return ()
    road = main_road(network, network_facts(network.net_file))
    return tuple(
        IncidentData(
            p.type, p.target_edge_id, p.start_at_sec, p.duration_sec, p.severity, p.lane_index
        )
        for p in plan_incidents(road, seed, duration_sec, per_hour)
    )


def run_weather(
    network: NetworkSpec, scenario: ScenarioSpec, setting: WeatherSetting, rain_all_run: bool
) -> tuple[WeatherPeriod, ...]:
    """The weather of a run, placed on the main road."""
    if setting is WeatherSetting.CLEAR and not rain_all_run:
        return ()
    roads = [e.edge for e in main_road(network, network_facts(network.net_file))]
    return plan_weather(
        setting,
        scenario.start_min,
        scenario.duration_sec,
        scenario.random_seed,
        roads,
        rain_all_run,
    )
