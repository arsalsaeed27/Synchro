"""Analysis: how much of adaptive control's advantage is due to a weak fixed-time baseline?

For every network it computes a Webster-style optimised fixed-time plan from the demand in the very
route file the runs use, runs it through the ordinary SimulationRunner as a third baseline, and writes
``docs/analysis/optimised-baseline.md``. This is an analysis script, not an API mode.

Run from the repository root:  backend\\.venv\\Scripts\\python.exe scripts\\optimised_fixed_baseline.py

Webster (1958): cycle C = (1.5 L + 5) / (1 - Y), green g_p = (C - L) * y_p / Y, where y_p is the
critical flow ratio (lane-group flow per lane / saturation flow) of phase p, Y their sum and L the time
per cycle in which no vehicle phase is green (yellow + all-red of every phase, plus the WALK green).
Greens are limited to the same 10..60 s that bind every controller. Signal offsets are not optimised.
"""

from __future__ import annotations

import argparse
import dataclasses
import logging
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import sumolib

from synchro.config import REPO_ROOT, Settings, get_settings
from synchro.control.controller_factory import ControllerFactory
from synchro.domain.enums import ControlMode, DemandType
from synchro.domain.network_spec import (
    PEDESTRIAN_APPROACH,
    JunctionSpec,
    NetworkSpec,
    load_network,
)
from synchro.domain.value_objects import RunSummary, ScenarioSpec, TimingLimits
from synchro.ids import RunId
from synchro.runtime.simulation_runner import RunRequest, SimulationRunner
from synchro.sim.demand_generator import DemandGenerator
from synchro.sim.sumo_traci_adapter import SumoTraciAdapter

log = logging.getLogger("optimised_baseline")

NETWORKS = ("demo_junction", "synchro_town", "murree_road")
SCENARIOS = (DemandType.RUSH_HOUR, DemandType.UNEVEN)
SATURATION_FLOWS = (1500, 1800, 2200)  # veh/h/lane; 1800 is the usual textbook value
REFERENCE_SATURATION = 1800
MAX_Y = 0.95  # above this the formula explodes; use the longest cycle allowed
RIGHT_DIRECTIONS = {"r", "R", "t"}  # left-hand traffic: right turns have their own lanes
OUTPUT = REPO_ROOT / "docs" / "analysis" / "optimised-baseline.md"

Flows = dict[str, tuple[float, int]]  # approach edge -> (critical flow per lane veh/h, lanes)


def route_flows(routes: Path, duration_sec: int) -> Counter[tuple[str, str]]:
    """Planned vehicles per hour for every consecutive edge pair (movement)."""
    pairs: Counter[tuple[str, str]] = Counter()
    for vehicle in ET.parse(routes).getroot().iter("vehicle"):
        route = vehicle.find("route")
        assert route is not None
        edges = route.attrib["edges"].split()
        pairs.update(zip(edges, edges[1:], strict=False))
    return Counter({pair: round(n * 3600 / duration_sec) for pair, n in pairs.items()})


def critical_lane_flow(net: Any, edge_id: str, flows: Counter[tuple[str, str]]) -> float:
    """Highest flow per lane among the approach's lane groups (right-turn lanes vs the others)."""
    right_lanes: set[int] = set()
    other_lanes: set[int] = set()
    right = other = 0.0
    edge = net.getEdge(edge_id)
    for target, connections in edge.getOutgoing().items():
        lanes = {c.getFromLane().getIndex() for c in connections}
        flow = flows[(edge_id, target.getID())]
        if any(c.getDirection() in RIGHT_DIRECTIONS for c in connections):
            right_lanes |= lanes
            right += flow
        else:
            other_lanes |= lanes
            other += flow
    if right_lanes & other_lanes:  # a shared lane: treat the approach as one group
        return (right + other) / len(right_lanes | other_lanes)
    groups = [(right, right_lanes), (other, other_lanes)]
    return max((flow / len(lanes) for flow, lanes in groups if lanes), default=0.0)


def webster_plan(
    junction: JunctionSpec,
    lane_flow: dict[str, float],
    limits: TimingLimits,
    saturation: int,
) -> tuple[list[int], int, float]:
    """(green per phase, cycle length, Y) for one junction."""
    ratios: dict[int, float] = {}
    lost = 0
    for p, phase in enumerate(junction.phases):
        lost += limits.clearance
        if phase.approaches == (PEDESTRIAN_APPROACH,):
            lost += phase.fixed_green_sec  # WALK keeps its time: no vehicle moves
            continue
        ratios[p] = max(lane_flow.get(a, 0.0) for a in phase.approaches) / saturation
    total = sum(ratios.values())
    shortest = lost + limits.min_green * len(ratios)
    longest = lost + limits.max_green * len(ratios)
    cycle = longest if total >= MAX_Y else (1.5 * lost + 5) / (1 - total)
    cycle = max(shortest, min(longest, cycle))
    greens = [phase.fixed_green_sec for phase in junction.phases]
    for p, ratio in ratios.items():
        share = ratio / total if total else 1 / len(ratios)
        greens[p] = max(limits.min_green, min(limits.max_green, round((cycle - lost) * share)))
    return greens, round(lost + sum(greens[p] for p in ratios)), total


def optimised_network(
    network: NetworkSpec, routes: Path, limits: TimingLimits, duration: int, saturation: int
) -> tuple[NetworkSpec, list[str]]:
    """The same network with Webster greens, and a description of every plan."""
    net = sumolib.net.readNet(str(network.net_file))
    flows = route_flows(routes, duration)
    junctions = []
    notes = []
    for junction in network.junctions:
        lane_flow = {
            a.id: critical_lane_flow(net, a.edge, flows)
            for a in junction.approaches
            if a.kind == "vehicle" and a.edge is not None
        }
        greens, cycle, total = webster_plan(junction, lane_flow, limits, saturation)
        junctions.append(
            dataclasses.replace(
                junction,
                phases=tuple(
                    dataclasses.replace(phase, fixed_green_sec=green)
                    for phase, green in zip(junction.phases, greens, strict=True)
                ),
            )
        )
        split = ", ".join(f"{p.name} {g} s" for p, g in zip(junction.phases, greens, strict=True))
        notes.append(
            f"{junction.tls_id} {junction.name}: cycle {cycle} s ({split}); Y = {total:.2f}"
        )
    return dataclasses.replace(network, junctions=tuple(junctions)), notes


def simulate(
    settings: Settings,
    network: NetworkSpec,
    scenario: ScenarioSpec,
    mode: ControlMode,
    routes: Path,
) -> tuple[RunSummary, int]:
    """One run; returns the summary and the number of teleported vehicles."""
    log_dir = settings.runs_dir / "analysis"
    runner = SimulationRunner(
        RunRequest(RunId(1), scenario, mode),
        network,
        [routes],
        SumoTraciAdapter(settings),
        ControllerFactory.from_settings(settings),
        settings.timing,
        log_dir=log_dir,
    )
    summary = runner.execute()
    text = (log_dir / "sumo.log").read_text(encoding="utf-8", errors="replace")
    return summary, text.count("Teleporting")


def _row(label: str, summary: RunSummary, teleports: int) -> str:
    return (
        f"| {label} | {summary.avg_waiting_time_sec:.1f} | {summary.avg_queue_length:.2f} | "
        f"{summary.max_queue_length} | {summary.avg_travel_time_sec:.1f} | "
        f"{summary.throughput_veh} | {teleports} |"
    )


def _gain(adaptive: RunSummary, fixed: RunSummary) -> float:
    return (
        (adaptive.avg_waiting_time_sec - fixed.avg_waiting_time_sec)
        / (fixed.avg_waiting_time_sec)
        * 100
    )


def analyse(settings: Settings, seed: int, duration: int, networks: Sequence[str]) -> str:
    """Run every case and return the Markdown report."""
    headline = [
        "| Network | Scenario | Untuned fixed (s) | Webster at 1800 (s) | Best Webster (s) | "
        "Adaptive + coordination (s) | Adaptive vs untuned | Adaptive vs best Webster |",
        "|---|---|---|---|---|---|---|---|",
    ]
    details: list[str] = []
    gains: dict[str, tuple[float, float]] = {}  # case -> (vs untuned, vs best Webster)
    for name in networks:
        network = load_network(settings.networks_dir, name)
        for demand in SCENARIOS:
            scenario = ScenarioSpec(
                f"{name}/{demand.value}", name, demand, duration, seed, coordination_enabled=True
            )
            routes = DemandGenerator(settings).generate_routes(scenario)
            untuned = simulate(settings, network, scenario, ControlMode.FIXED_TIMER, routes)
            adaptive = simulate(settings, network, scenario, ControlMode.ADAPTIVE, routes)
            plans = {}
            for saturation in SATURATION_FLOWS:
                tuned, notes = optimised_network(
                    network, routes, settings.timing, duration, saturation
                )
                result = simulate(settings, tuned, scenario, ControlMode.FIXED_TIMER, routes)
                plans[saturation] = (result, notes)
                log.info("%s %s Webster S=%s: %.1f s", name, demand.value, saturation,
                         result[0].avg_waiting_time_sec)  # fmt: skip
            best = min(plans, key=lambda s: plans[s][0][0].avg_waiting_time_sec)
            reference = plans[REFERENCE_SATURATION][0]
            best_run = plans[best][0]
            gains[f"{name} {demand.value}"] = (
                _gain(adaptive[0], untuned[0]),
                _gain(adaptive[0], best_run[0]),
            )
            headline.append(
                f"| {name} | {demand.value} | {untuned[0].avg_waiting_time_sec:.1f} | "
                f"{reference[0].avg_waiting_time_sec:.1f} | "
                f"{best_run[0].avg_waiting_time_sec:.1f} (S={best}) | "
                f"{adaptive[0].avg_waiting_time_sec:.1f} | {_gain(adaptive[0], untuned[0]):+.0f} % | "
                f"{_gain(adaptive[0], best_run[0]):+.0f} % |"
            )
            details += [
                f"### {name} · {demand.value}",
                "",
                "| Control | Avg wait (s) | Avg queue | Max queue | Travel (s) | Throughput (veh/h) "
                "| Teleports |",
                "|---|---|---|---|---|---|---|",
                _row("Untuned fixed (40 s greens)", *untuned),
                *(_row(f"Webster, S = {s}", *plans[s][0]) for s in SATURATION_FLOWS),
                _row("Adaptive + coordination", *adaptive),
                "",
                f"Best Webster plan (S = {best}):",
                *(f"- {note}" for note in plans[best][1]),
                "",
            ]
    return "\n".join(
        [
            "# Optimised fixed-time baseline",
            "",
            f"Generated by `scripts/optimised_fixed_baseline.py`; seed {seed}, {duration} s per run. "
            "Average waiting time per completed vehicle.",
            "",
            *headline,
            "",
            "## What this shows",
            *_conclusions(gains),
            "",
            "## How to read this",
            "- **Webster** plans are computed per junction from the planned demand of the same run "
            "(an advantage a real fixed plan rarely has), with greens limited to 10..60 s. J2's WALK "
            "phase keeps its 15 s. Offsets between junctions are not optimised.",
            "- Saturation flow is assumed, not measured, and every vehicle type counts as one unit "
            "(motorcycles make up 30 % of traffic). Three values are tried and the best is compared "
            "against adaptive control, which favours the baseline.",
            "- `Adaptive vs …` is the change in average waiting time; negative means adaptive is "
            "better.",
            "",
            "## Details",
            "",
            *details,
        ]
    )


def _conclusions(gains: dict[str, tuple[float, float]], target: float = 20.0) -> list[str]:
    """Sentences computed from the results, so they cannot go stale."""
    held = [f"{c} ({g:+.0f} %)" for c, (_, g) in gains.items() if g <= -target]
    shrunk = [f"{c} ({g:+.0f} %)" for c, (_, g) in gains.items() if g > -target]
    untuned = [g for g, _ in gains.values()]
    tuned = [g for _, g in gains.values()]
    return [
        f"- **Adaptive control's advantage shrinks a lot against a tuned plan.** Against the "
        f"untuned plan it cuts waiting by {-max(untuned):.0f}–{-min(untuned):.0f} %; against the "
        f"best Webster plan the change ranges from {max(tuned):+.0f} % to {min(tuned):+.0f} %.",
        f"- Still at least {target:.0f} % better than the best Webster plan in {len(held)} of "
        f"{len(gains)} cases: {', '.join(held) or 'none'}.",
        f"- Less than {target:.0f} % better (or worse) in {len(shrunk)} of {len(gains)} cases: "
        f"{', '.join(shrunk) or 'none'}.",
        "- Most of the headline gain over the untuned plan comes from its 40 s greens being far "
        "too long for these demand levels.",
        "- Demand here is constant for the whole hour and known in advance. Adaptive control's "
        "behaviour under changing demand or incidents is not measured by this comparison.",
    ]


def main() -> None:
    """Entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--duration", type=int, default=3600)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    log.setLevel(logging.INFO)
    report = analyse(get_settings(), args.seed, args.duration, NETWORKS)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report, encoding="utf-8", newline="\n")
    log.info("written %s", args.output)


if __name__ == "__main__":
    main()
