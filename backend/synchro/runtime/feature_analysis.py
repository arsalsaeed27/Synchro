"""The three per-feature comparisons: ``python -m synchro.runtime.feature_analysis``.

F2 demand presets (fixed against adaptive), F3 coordination (adaptive with and without) and F4 one
incident at a time (before / during / after). Writes a table and a chart-ready JSON file for each to
``docs/analysis/`` and the same JSON to the web app, which shows it as measured offline.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any, Final

from synchro.config import Settings, get_settings
from synchro.control.controller_factory import ControllerFactory
from synchro.domain.enums import ControlMode, DemandType
from synchro.domain.incidents import (
    Accident,
    Breakdown,
    DemandSurge,
    EmergencyVehicle,
    IncidentSpec,
    RainShower,
    RoadBlockage,
    SpeedRestriction,
)
from synchro.domain.network_spec import load_network
from synchro.domain.value_objects import RunSummary, ScenarioSpec
from synchro.ids import EdgeId, IncidentId, RunId
from synchro.runtime.incident_impact import IncidentImpact
from synchro.runtime.simulation_runner import RunRequest, SimulationRunner
from synchro.sim.demand_generator import DemandGenerator
from synchro.sim.sumo_traci_adapter import SumoTraciAdapter

log = logging.getLogger(__name__)

ROOT: Final = Path(__file__).resolve().parents[3]
DOCS: Final = ROOT / "docs" / "analysis"
WEB: Final = ROOT / "frontend" / "src" / "data"
SEED: Final = 2026
HOUR: Final = 3600
TOWN: Final = "synchro_town"
F3_NETWORKS: Final = (TOWN, "murree_road")
F4_DURATION: Final = 1200
CONTROL: Final = "NO_INCIDENT"
F4_START: Final = 450  # leaves a full five minutes before, and time after

PRESETS: Final = (
    DemandType.RUSH_HOUR,
    DemandType.UNEVEN,
    DemandType.ROUTINE,
    DemandType.SCHOOL_DISMISSAL,
)
METRICS: Final = ("avg_waiting_time_sec", "avg_queue_length", "avg_travel_time_sec")


def coordination_inputs(network: str, demand: DemandType) -> tuple[ScenarioSpec, ScenarioSpec]:
    """The two scenarios of an F3 pair: identical except that coordination is on, then off."""
    scenario = ScenarioSpec(
        name=f"f3/{network}/{demand.value}",
        network=network,
        demand_type=demand,
        duration_sec=HOUR,
        random_seed=SEED,
        coordination_enabled=True,
    )
    return scenario, replace(scenario, coordination_enabled=False)


def isolated_incidents() -> tuple[tuple[str, IncidentSpec], ...]:
    """One incident of each type on synchro_town's main road, each for its own run."""

    def at(edge: str, duration: int) -> dict[str, Any]:
        return {
            "incident_id": IncidentId(1),
            "target_edge_id": EdgeId(edge),
            "start_at_sec": F4_START,
            "duration_sec": duration,
        }

    return (
        # the control: a "limit" no vehicle can reach changes nothing, but marks the same windows
        (CONTROL, SpeedRestriction(**at("wb_e_j3", 180), max_speed_mps=100.0)),
        ("BREAKDOWN", Breakdown(**at("wb_e_j3", 180), lane_index=1)),
        ("ACCIDENT", Accident(**at("wb_e_j3", 180), lane_index=1, vehicles=3)),
        ("ROAD_BLOCKAGE", RoadBlockage(**at("eb_p2_j2", 60))),
        ("DEMAND_SURGE", DemandSurge(**at("wb_p1_j1", 180))),
        ("EMERGENCY_VEHICLE", EmergencyVehicle(**at("eb_p3_j3", 180))),
        ("RAIN", RainShower(**at("eb_w_p1", 180))),
    )


def percent(new: float | None, old: float | None) -> float | None:
    """Change from ``old`` to ``new`` in percent; None when it has no meaning."""
    if new is None or old is None or old == 0:
        return None
    return round((new - old) / old * 100, 1)


class _Analysis:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def run(
        self, scenario: ScenarioSpec, mode: ControlMode, incidents: Sequence[IncidentSpec] = ()
    ) -> tuple[RunSummary, tuple[IncidentImpact, ...]]:
        s = self.settings
        runner = SimulationRunner(
            RunRequest(RunId(1), scenario, mode, incidents=tuple(incidents)),
            load_network(s.networks_dir, scenario.network),
            [DemandGenerator(s).generate_routes(scenario)],
            SumoTraciAdapter(s),
            ControllerFactory.from_settings(s),
            s.timing,
            preempt_distance_m=s.preempt_distance_m,
        )
        return runner.execute(), runner.collector.impacts()

    def summary(self, scenario: ScenarioSpec, mode: ControlMode) -> dict[str, float]:
        result, _ = self.run(scenario, mode)
        return {name: getattr(result, name) for name in METRICS}


def _row(first: dict[str, float], second: dict[str, float]) -> dict[str, float | None]:
    return {name: percent(second[name], first[name]) for name in METRICS}


def _write(name: str, data: dict[str, Any], lines: Sequence[str]) -> None:
    text = json.dumps(data, indent=2) + "\n"
    for folder in (DOCS, WEB):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{name}.json").write_text(text, encoding="utf-8", newline="\n")
    (DOCS / f"{name}.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def _cell(value: float | None, suffix: str = "") -> str:
    return "–" if value is None else f"{value:.1f}{suffix}"


def _triples(first: dict[str, float], second: dict[str, float]) -> str:
    change = _row(first, second)
    return " | ".join(
        f"{_cell(first[m])} → {_cell(second[m])} ({_cell(change[m], '%')})" for m in METRICS
    )


HEAD: Final = "Wait (s) | Queue (veh) | Travel (s)"


def scenarios(analysis: _Analysis) -> list[dict[str, Any]]:
    """F2; also returns the rows, whose adaptive half F3 reuses."""
    rows: list[dict[str, Any]] = []
    for demand in PRESETS:
        scenario, _ = coordination_inputs(TOWN, demand)
        fixed = analysis.summary(scenario, ControlMode.FIXED_TIMER)
        adaptive = analysis.summary(scenario, ControlMode.ADAPTIVE)
        rows.append(
            {
                "scenario": demand.value,
                "fixed": fixed,
                "adaptive": adaptive,
                "change_pct": _row(fixed, adaptive),
            }
        )
    _write(
        "f2-scenarios",
        {"network": TOWN, "seed": SEED, "duration_sec": HOUR, "rows": rows},
        [
            "# F2 Traffic scenarios: fixed timer → adaptive",
            "",
            f"{TOWN}, seed {SEED}, {HOUR} s, no incidents. One seed.",
            "",
            f"| Scenario | {HEAD} |",
            "|---|---|---|---|",
            *(f"| {r['scenario']} | {_triples(r['fixed'], r['adaptive'])} |" for r in rows),
        ],
    )
    return rows


def coordination(analysis: _Analysis, town: list[dict[str, Any]]) -> None:
    """F3: coordination off → on."""
    known = {r["scenario"]: r["adaptive"] for r in town}
    rows: list[dict[str, Any]] = []
    for network in F3_NETWORKS:
        for demand in PRESETS:
            on_spec, off_spec = coordination_inputs(network, demand)
            on = known[demand.value] if network == TOWN else None
            on = on or analysis.summary(on_spec, ControlMode.ADAPTIVE)
            off = analysis.summary(off_spec, ControlMode.ADAPTIVE)
            rows.append(
                {
                    "network": network,
                    "scenario": demand.value,
                    "off": off,
                    "on": on,
                    "change_pct": _row(off, on),
                }
            )
    _write(
        "f3-coordination",
        {"seed": SEED, "duration_sec": HOUR, "rows": rows},
        [
            "# F3 Coordination: adaptive without → with",
            "",
            f"Seed {SEED}, {HOUR} s, no incidents. Negative = coordination helps. One seed.",
            "The 'without' runs use the command line's analysis option; the app keeps the lock.",
            "",
            f"| Network | Scenario | {HEAD} |",
            "|---|---|---|---|---|",
            *(
                f"| {r['network']} | {r['scenario']} | {_triples(r['off'], r['on'])} |"
                for r in rows
            ),
        ],
    )


def incidents(analysis: _Analysis) -> None:
    """F4: one incident per run, so each figure belongs to one incident."""
    scenario = ScenarioSpec(
        "f4", TOWN, DemandType.RUSH_HOUR, F4_DURATION, SEED, coordination_enabled=True
    )
    rows: list[dict[str, Any]] = []
    for kind, incident in isolated_incidents():
        for mode in (ControlMode.FIXED_TIMER, ControlMode.ADAPTIVE):
            run_scenario = replace(scenario, coordination_enabled=mode is ControlMode.ADAPTIVE)
            _, impacts = analysis.run(run_scenario, mode, [incident])
            impact = impacts[0].to_dict()
            keys = ("waiting_sec", "queue_veh", "travel_sec")
            rows.append(
                {
                    "type": kind,
                    "mode": mode.value,
                    **impact,
                    "during_change_pct": {
                        k: percent(impact["during"][k], impact["before"][k]) for k in keys
                    },
                    "after_change_pct": {
                        k: percent(impact["after"][k], impact["before"][k]) for k in keys
                    },
                }
            )

    def three(r: dict[str, Any], key: str) -> str:
        values = " / ".join(_cell(r[w][key]) for w in ("before", "during", "after"))
        changes = ", ".join(
            _cell(r[c][key], "%") for c in ("during_change_pct", "after_change_pct")
        )
        return f"{values} ({changes})"

    _write(
        "f4-incidents",
        {"network": TOWN, "seed": SEED, "scenario": "RUSH_HOUR", "rows": rows},
        [
            "# F4 Incidents: before / during / after, one incident at a time",
            "",
            f"{TOWN} rush hour, seed {SEED}. **One seed.** Each row is a separate "
            f"{F4_DURATION} s run with a single incident at {F4_START} s.",
            f"{CONTROL} is the control: the same windows with nothing happening. Rush hour builds up "
            "by itself, so read every row against it.",
            "Windows: 5 min before the start, the incident, 5 min after its end. In brackets: change",
            "during and after, against before. An ambulance incident ends when it arrives.",
            "Wait and travel are means of the trips finishing in a window, so short incidents "
            "show late.",
            "",
            "| Incident | Control | Lasted (s) | Wait (s) | Queue (veh) | Travel (s) |",
            "|---|---|---|---|---|---|",
            *(
                f"| {r['type']} | {r['mode']} | {r['ended_sec'] - r['started_sec']:.0f} | "
                f"{three(r, 'waiting_sec')} | {three(r, 'queue_veh')} | {three(r, 'travel_sec')} |"
                for r in rows
            ),
        ],
    )


def main() -> None:
    """Run all three and write their files."""
    logging.basicConfig(level=logging.WARNING)
    settings = get_settings()
    # its own route folder and port, so it can run beside a comparison
    analysis = _Analysis(
        settings.model_copy(
            update={
                "runs_dir": settings.runs_dir / "analysis",
                "traci_base_port": settings.traci_base_port + 80,
            }
        )
    )
    incidents(analysis)
    coordination(analysis, scenarios(analysis))


if __name__ == "__main__":
    main()
