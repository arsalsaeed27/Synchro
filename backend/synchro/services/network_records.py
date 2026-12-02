"""Turn a built network (network.json + .net.xml) into its database entities."""

from __future__ import annotations

from pathlib import Path
from typing import Final

from synchro.domain.entities import (
    Approach,
    Detector,
    Junction,
    RoadLink,
    RoadNetwork,
    SignalPhase,
    SignalPlan,
)
from synchro.domain.enums import DetectorType
from synchro.domain.network_spec import JunctionSpec, NetworkSpec
from synchro.domain.value_objects import TimingLimits
from synchro.repositories.entity_repositories import NetworkRepository
from synchro.sim.network_facts import NetworkFacts

LANE_CAPACITY_VPH: Final = 1800  # textbook saturation flow per lane
MAX_APPROACH_NAME: Final = 8


def _junction(spec: JunctionSpec, facts: NetworkFacts, limits: TimingLimits) -> Junction:
    states = facts.signal_states(spec.tls_id)
    cycle = sum(p.fixed_green_sec + limits.clearance for p in spec.phases)
    return Junction(
        sumo_tls_id=spec.tls_id,
        name=spec.name,
        approaches=[
            Approach(
                direction=a.id[:MAX_APPROACH_NAME],
                lanes=len(facts.car_lanes(a.edge)),
                capacity_vph=len(facts.car_lanes(a.edge)) * LANE_CAPACITY_VPH,
                detectors=[
                    *(Detector(sumo_detector_id=d, type=DetectorType.E2) for d in a.e2_detectors),
                    *(Detector(sumo_detector_id=d, type=DetectorType.E1) for d in a.e1_detectors),
                ],
            )
            for a in spec.approaches
            if a.kind == "vehicle" and a.edge is not None
        ],
        signal_plan=SignalPlan(
            cycle_length_sec=cycle,
            phases=[
                SignalPhase(
                    index=i,
                    state_string=states[p.green_index],
                    min_green_sec=limits.min_green,
                    max_green_sec=limits.max_green,
                )
                for i, p in enumerate(spec.phases)
            ],
        ),
    )


def store_built_network(
    repo: NetworkRepository, spec: NetworkSpec, facts: NetworkFacts, limits: TimingLimits
) -> RoadNetwork:
    """Insert the network with its junctions, approaches, detectors, plans and road links."""
    network = repo.add(
        RoadNetwork(
            name=spec.name,
            title=spec.title,
            net_file_path=str(Path(spec.name) / spec.net_file.name),
            simulatable=True,
            junctions=[_junction(j, facts, limits) for j in spec.junctions],
        )
    )
    ids = repo.junction_ids(network.id)
    network.road_links = [
        RoadLink(
            network_id=network.id,
            from_junction_id=ids[link.from_tls],
            to_junction_id=ids[link.to_tls],
            sumo_edge_id=link.edges[0].id if link.edges else link.id,
            length_m=link.length_m,
            capacity_veh=link.capacity_veh,
        )
        for link in spec.links
    ]
    repo.session.flush()
    return network
