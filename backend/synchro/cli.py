"""Command line: ``python -m synchro.cli build-networks | run | compare`` (SIMULATION.md §10).

Results tables are the command's output and go to stdout; diagnostics go through ``logging`` to
stderr, tagged with the run id.
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TextIO

from sqlalchemy.exc import SQLAlchemyError

from synchro.config import NETWORK_BUILD_SCRIPT, Settings, get_settings
from synchro.domain.enums import ControlMode, DemandType, RunSpeed, Weather
from synchro.domain.incidents import (
    DemandSurge,
    EmergencyVehicle,
    IncidentSpec,
    LaneClosure,
    RoadBlockage,
    SpeedRestriction,
)
from synchro.domain.network_spec import load_network
from synchro.domain.value_objects import ComparisonResult, RunSummary, ScenarioSpec
from synchro.domain.weather import WeatherPeriod, WeatherSetting
from synchro.errors import DomainValidationError, SimulationError, SynchroError
from synchro.ids import EdgeId, IncidentId, RunId
from synchro.logging_context import LOG_FORMAT, RunIdFilter
from synchro.repositories.database import Database
from synchro.runtime.comparison import ComparisonRecord, compare_scenario, run_once
from synchro.services.auto_incidents import automatic_incidents, run_weather
from synchro.services.incident_rules import to_spec
from synchro.services.seed_service import SeedService
from synchro.sim.demand_generator import DemandGenerator
from synchro.sim.geometry import cached_geometry

log = logging.getLogger("synchro.cli")

DEFAULT_DURATION_SEC = 3600
DEFAULT_SEED = 2026
MODES = {"adaptive": ControlMode.ADAPTIVE, "fixed": ControlMode.FIXED_TIMER}
SCENARIOS = {d.value.lower(): d for d in DemandType}
NETWORKS = ("demo_junction", "synchro_town", "murree_road")


def use_utf8(stream: TextIO) -> None:
    """Switch a text stream to UTF-8 (decision reasons contain '→' and phase names 'E–W').

    On Windows, redirected/piped stdio defaults to the ANSI code page (cp1252), which cannot encode
    '→' (logging printed it as '\\u2192') and garbles '–'. See docs/debugging-log.md BUG-005.
    """
    if isinstance(stream, io.TextIOWrapper) and stream.encoding.lower() not in ("utf-8", "utf8"):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def configure_logging(verbose: bool) -> None:
    """Log to stderr as ``time LEVEL [run N] logger: message``."""
    use_utf8(sys.stdout)
    use_utf8(sys.stderr)
    handler = logging.StreamHandler(sys.stderr)
    handler.addFilter(RunIdFilter())
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.DEBUG if verbose else logging.INFO)


def _out(text: str) -> None:
    """Write command results (not diagnostics) to stdout."""
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


# ------------------------------------------------------------------------------------ commands
def seed_database(settings: Settings, demo: bool = False) -> None:
    """Create whatever the database is missing (run ``alembic upgrade head`` first)."""
    database = Database(settings.database_url)
    try:
        with database.session() as session:
            report = SeedService(session, settings).run(demo=demo)
    except SQLAlchemyError as e:
        raise DomainValidationError(
            "Database error while seeding. Is Postgres running and migrated "
            f"(docker compose up -d db; alembic upgrade head)? {type(e).__name__}"
        ) from e
    finally:
        database.dispose()
    _out(
        f"seeded: {report.users} users, {report.networks} networks, "
        f"{report.scenarios} scenarios created (existing ones left unchanged)"
    )


def build_networks(settings: Settings, only: str | None) -> None:
    """Run the reproducible network builders in sumo/build/."""
    cmd = [
        sys.executable,
        str(NETWORK_BUILD_SCRIPT),
        "--sumo-home", str(settings.require_sumo_home()),
        "--out", str(settings.networks_dir),
    ]  # fmt: skip
    if only:
        cmd += ["--only", only]
    result = subprocess.run(cmd, check=False)
    if result.returncode != 0:
        raise SimulationError(f"network build failed (exit code {result.returncode})")
    for name in [only] if only else NETWORKS:
        network = load_network(settings.networks_dir, name)
        cached_geometry(network.folder, network.net_file, network)  # geometry.json for the API
    _out(f"networks built in {settings.networks_dir}")


INCIDENT_HELP = (
    "TYPE:EDGE[:START[:DURATION[:VALUE]]], repeatable. TYPE = lane_closure (VALUE = lane index), "
    "road_blockage, speed_restriction (VALUE = km/h), demand_surge (VALUE = multiplier), ambulance. "
    "E.g. ambulance:eb_j2_u:300"
)
_INCIDENT_TYPES: dict[str, type[IncidentSpec]] = {
    "lane_closure": LaneClosure,
    "road_blockage": RoadBlockage,
    "speed_restriction": SpeedRestriction,
    "demand_surge": DemandSurge,
    "ambulance": EmergencyVehicle,
}


def parse_incident(text: str, number: int) -> IncidentSpec:
    """Turn a ``--incident`` argument into an incident (see ``INCIDENT_HELP``)."""
    parts = text.split(":")
    if not 2 <= len(parts) <= 5 or parts[0] not in _INCIDENT_TYPES:
        raise DomainValidationError(f"Bad --incident {text!r}: {INCIDENT_HELP}")
    kind, edge, *rest = parts
    try:
        options: dict[str, Any] = {
            "incident_id": IncidentId(number),
            "target_edge_id": EdgeId(edge),
        }
        if rest:
            options["start_at_sec"] = int(rest[0])
        if len(rest) > 1:
            options["duration_sec"] = int(rest[1])
        if len(rest) > 2:
            if kind == "lane_closure":
                options["lane_index"] = int(rest[2])
            elif kind == "speed_restriction":
                options["max_speed_mps"] = float(rest[2]) / 3.6
            elif kind == "demand_surge":
                options["severity"] = float(rest[2])
            else:
                raise DomainValidationError(f"{kind} takes no VALUE")
    except ValueError as e:
        raise DomainValidationError(f"Bad number in --incident {text!r}") from e
    return _INCIDENT_TYPES[kind](**options)


def _scenario(
    network: str, scenario: str, seed: int, duration: int, coordination: bool = True
) -> ScenarioSpec:
    demand = SCENARIOS[scenario]
    return ScenarioSpec(
        name=f"{network}/{scenario}/seed{seed}",
        network=network,
        demand_type=demand,
        duration_sec=duration,
        random_seed=seed,
        coordination_enabled=coordination,
    )


def _summary_rows(s: RunSummary) -> list[tuple[str, str]]:
    return [
        ("Avg waiting time (s)", f"{s.avg_waiting_time_sec:.1f}"),
        ("Avg queue (veh)", f"{s.avg_queue_length:.2f}"),
        ("Max queue (veh)", str(s.max_queue_length)),
        ("Avg travel time (s)", f"{s.avg_travel_time_sec:.1f}"),
        ("Throughput (veh/h)", str(s.throughput_veh)),
        ("Vehicles completed", str(s.vehicles_completed)),
    ]


def format_comparison(title: str, fixed: RunSummary, adaptive: RunSummary) -> str:
    """Fixed vs adaptive table with % change."""
    cmp = ComparisonResult.of(adaptive, fixed)
    changes = [
        cmp.waiting_time_change_pct,
        cmp.queue_change_pct,
        ComparisonResult.percent_change(adaptive.max_queue_length, fixed.max_queue_length),
        cmp.travel_time_change_pct,
        cmp.throughput_change_pct,
        ComparisonResult.percent_change(adaptive.vehicles_completed, fixed.vehicles_completed),
    ]
    header = f"{'Metric':<24}{'Fixed-timer':>14}{'Adaptive':>12}{'Change':>11}"
    lines = [title, "", header, "-" * len(header)]
    for (label, f), (_, a), ch in zip(
        _summary_rows(fixed), _summary_rows(adaptive), changes, strict=True
    ):
        lines.append(f"{label:<24}{f:>14}{a:>12}{ch:>+10.1f}%")
    lines.append("")
    lines.append("Change = (adaptive - fixed) / fixed. Lower is better except throughput.")
    return "\n".join(lines)


def _title(record: ComparisonRecord) -> str:
    sc = record.scenario
    return (
        f"SYNCHRO compare | network {sc.network} | scenario {sc.demand_type.value} | "
        f"seed {sc.random_seed} | {sc.duration_sec} s"
    )


def compare(
    settings: Settings,
    network: str,
    scenario_name: str,
    seed: int,
    duration: int,
    coordination: bool = True,
    incidents: Sequence[IncidentSpec] = (),
    auto: bool = False,
    weather: Weather = Weather.CLEAR,
) -> ComparisonRecord:
    """Run fixed-timer then adaptive on identical demand and identical disruption."""
    scenario = _scenario(network, scenario_name, seed, duration, coordination)
    incidents = (*incidents, *disruption(settings, scenario, auto))
    periods = weather_of(settings, scenario, weather)
    return compare_scenario(settings, scenario, incidents, periods)


def weather_of(
    settings: Settings, scenario: ScenarioSpec, weather: Weather
) -> tuple[WeatherPeriod, ...]:
    """``--weather rain``: rain for the whole run."""
    if weather is Weather.CLEAR:
        return ()
    network = load_network(settings.networks_dir, scenario.network)
    return run_weather(network, scenario, WeatherSetting.CLEAR, True)


def disruption(settings: Settings, scenario: ScenarioSpec, auto: bool) -> list[IncidentSpec]:
    """The automatic incidents of a command-line run (ids from 1000, clear of --incident)."""
    if not auto:
        return []
    network = load_network(settings.networks_dir, scenario.network)
    planned = automatic_incidents(
        network,
        scenario.random_seed,
        scenario.duration_sec,
        auto,
        settings.incidents_per_hour,
    )
    return [to_spec(data, n) for n, data in enumerate(planned, 1000)]


def compare_all(
    settings: Settings,
    networks: Sequence[str],
    scenarios: Sequence[str],
    seed: int,
    duration: int,
    coordination: bool = True,
    auto: bool = False,
    weather: Weather = Weather.CLEAR,
) -> list[ComparisonRecord]:
    """Every network x scenario, printing each table as soon as it is ready."""
    records = []
    for network in networks:
        for scenario_name in scenarios:
            record = compare(
                settings, network, scenario_name, seed, duration, coordination, (), auto, weather
            )
            _out(format_comparison(_title(record), record.fixed, record.adaptive) + "\n")
            records.append(record)
    return records


def write_json(path: Path, records: Sequence[ComparisonRecord], coordination: bool) -> None:
    """Write comparison results; identical inputs give an identical file."""
    first = records[0].scenario
    document = {
        "seed": first.random_seed,
        "duration_sec": first.duration_sec,
        "coordination": coordination,
        "comparisons": [r.to_dict() for r in records],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8", newline="\n")


# ---------------------------------------------------------------------------------------- main
def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m synchro.cli", description=__doc__)
    p.add_argument("-v", "--verbose", action="store_true", help="debug logging (every decision)")
    sub = p.add_subparsers(dest="command", required=True)

    b = sub.add_parser("build-networks", help="build every SUMO network from source")
    b.add_argument("--only", choices=NETWORKS)

    s = sub.add_parser(
        "seed", help="create demo users, networks and preset scenarios in the database"
    )
    s.add_argument("--demo", action="store_true", help="also add the three demonstration scenarios")

    for name in ("run", "compare"):
        c = sub.add_parser(name, help=f"{name} a scenario")
        # compare --all picks networks, scenarios and the seed itself (checked in main)
        required = name == "run"
        c.add_argument("--network", required=required, choices=NETWORKS)
        c.add_argument("--scenario", required=required, choices=sorted(SCENARIOS))
        c.add_argument("--seed", type=int, required=required)
        c.add_argument("--duration", type=int, default=DEFAULT_DURATION_SEC)
        c.add_argument(
            "--no-coordination",
            action="store_true",
            help="adaptive control without the spillback guard and green wave",
        )
        c.add_argument("--incident", action="append", default=[], help=INCIDENT_HELP)
        c.add_argument(
            "--auto-incidents", action="store_true", help="add the seeded incident schedule"
        )
        c.add_argument("--weather", choices=["clear", "rain"], default="clear")
        if name == "run":
            c.add_argument("--mode", required=True, choices=sorted(MODES))
            c.add_argument("--speed", choices=[s.value for s in RunSpeed], default="max")
            c.add_argument("--gui", action="store_true", help="use sumo-gui (visual debugging)")
        else:
            c.add_argument(
                "--all",
                action="store_true",
                help="every network and scenario (narrow with --network / --scenario)",
            )
            c.add_argument("--json", type=Path, help="also write the results to this JSON file")
    return p


def run_compare(
    settings: Settings, args: argparse.Namespace, incidents: Sequence[IncidentSpec]
) -> None:
    """The ``compare`` command: one scenario, or all of them with ``--all``."""
    coordination = not args.no_coordination
    auto, weather = args.auto_incidents, Weather(args.weather.upper())
    if args.all:
        if incidents:
            raise DomainValidationError("--incident needs one network; do not combine with --all")
        records = compare_all(
            settings,
            [args.network] if args.network else NETWORKS,
            [args.scenario] if args.scenario else sorted(SCENARIOS),
            DEFAULT_SEED if args.seed is None else args.seed,
            args.duration,
            coordination,
            auto,
            weather,
        )
    else:
        if not (args.network and args.scenario and args.seed is not None):
            raise DomainValidationError("compare needs --network, --scenario and --seed, or --all")
        record = compare(
            settings,
            args.network,
            args.scenario,
            args.seed,
            args.duration,
            coordination,
            incidents,
            auto,
            weather,
        )
        _out(format_comparison(_title(record), record.fixed, record.adaptive))
        records = [record]
    if args.json:
        write_json(args.json, records, coordination)
        _out(f"results written to {args.json}")


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point; returns the process exit code."""
    args = _parser().parse_args(argv)
    configure_logging(args.verbose)
    settings = get_settings()
    try:
        incidents = [parse_incident(x, n) for n, x in enumerate(getattr(args, "incident", []), 1)]
        if args.command == "build-networks":
            build_networks(settings, args.only)
        elif args.command == "seed":
            seed_database(settings, args.demo)
        elif args.command == "run":
            scenario = _scenario(
                args.network, args.scenario, args.seed, args.duration, not args.no_coordination
            )
            routes = DemandGenerator(settings).generate_routes(scenario)
            mode = MODES[args.mode]
            summary = run_once(
                settings,
                scenario,
                mode,
                RunId(1),
                routes,
                RunSpeed(args.speed),
                args.gui,
                [*incidents, *disruption(settings, scenario, args.auto_incidents)],
                weather_of(settings, scenario, Weather(args.weather.upper())),
            )
            _out(f"SYNCHRO run | {scenario.name} | {mode.value} | {args.duration} s\n")
            _out("\n".join(f"{label:<24}{value:>12}" for label, value in _summary_rows(summary)))
        else:
            run_compare(settings, args, incidents)
    except SynchroError as e:
        log.error("%s: %s", type(e).__name__, e.message)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
