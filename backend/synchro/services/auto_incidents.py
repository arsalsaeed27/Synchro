"""Turns a network's main road into the scheduler's input and its output into incident data."""

from __future__ import annotations

from synchro.control.incident_scheduler import (
    DEFAULT_PER_HOUR,
    MainEdge,
    plan_incidents,
    plan_weather,
)
from synchro.domain.enums import IncidentType, Weather
from synchro.domain.network_spec import NetworkSpec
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
    weather: Weather,
    per_hour: int = DEFAULT_PER_HOUR,
) -> tuple[IncidentData, ...]:
    """Everything a run's options add to its scenario: all-day rain and/or the seeded schedule."""
    if not auto and weather is Weather.CLEAR:
        return ()
    road = main_road(network, network_facts(network.net_file))
    planned: list[IncidentData] = []
    if weather is Weather.RAIN and road:
        planned.append(IncidentData(IncidentType.RAIN, road[0].edge, 0, duration_sec))
    if auto:
        dry = weather is Weather.CLEAR  # no local showers when it already rains everywhere
        planned += [
            IncidentData(
                p.type, p.target_edge_id, p.start_at_sec, p.duration_sec, p.severity, p.lane_index
            )
            for p in plan_weather(road, seed, duration_sec, dry)
            + plan_incidents(road, seed, duration_sec, weather is Weather.CLEAR, per_hour)
        ]
    return tuple(planned)
