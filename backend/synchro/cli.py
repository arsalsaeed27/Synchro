"""Command line: ``python -m synchro.cli build-networks | run | compare`` (SIMULATION.md §10).

Results tables are the command's output and go to stdout; diagnostics go through ``logging`` to
stderr, tagged with the run id.
"""

from __future__ import annotations

import argparse
import io
import logging
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from synchro.config import NETWORK_BUILD_SCRIPT, Settings, get_settings
from synchro.control.controller_factory import ControllerFactory
from synchro.domain.enums import ControlMode, DemandType, RunSpeed
from synchro.domain.network_spec import load_network
from synchro.domain.value_objects import ComparisonResult, RunSummary, ScenarioSpec
from synchro.errors import SimulationError, SynchroError
from synchro.ids import RunId
from synchro.logging_context import LOG_FORMAT, RunIdFilter
from synchro.runtime.simulation_runner import RunRequest, SimulationRunner
from synchro.sim.demand_generator import DemandGenerator
from synchro.sim.sumo_traci_adapter import SumoTraciAdapter

log = logging.getLogger("synchro.cli")

DEFAULT_DURATION_SEC = 3600
MODES = {"adaptive": ControlMode.ADAPTIVE, "fixed": ControlMode.FIXED_TIMER}
SCENARIOS = {d.value.lower(): d for d in DemandType}
NETWORKS = ("demo_junction", "synchro_town")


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
    _out(f"networks built in {settings.networks_dir}")


def _scenario(network: str, scenario: str, seed: int, duration: int) -> ScenarioSpec:
    demand = SCENARIOS[scenario]
    return ScenarioSpec(
        name=f"{network}/{scenario}/seed{seed}",
        network=network,
        demand_type=demand,
        duration_sec=duration,
        random_seed=seed,
    )


def run_once(
    settings: Settings,
    scenario: ScenarioSpec,
    mode: ControlMode,
    run_id: RunId,
    routes: Path,
    speed: RunSpeed = RunSpeed.MAX,
    gui: bool = False,
) -> RunSummary:
    """Run one scenario with one controller and return its summary."""
    network = load_network(settings.networks_dir, scenario.network)
    runner = SimulationRunner(
        RunRequest(run_id, scenario, mode, speed=speed, gui=gui),
        network,
        [routes],
        SumoTraciAdapter(settings),
        ControllerFactory.from_settings(settings),
        settings.timing,
        log_dir=settings.runs_dir / network.name / "logs" / f"run{run_id}-{mode.value.lower()}",
    )
    summary = runner.execute()
    if mode is ControlMode.ADAPTIVE:
        for junction in network.junctions:
            scores = runner.scores_of(junction.tls_id)
            log.debug("%s final phase scores %s", junction.tls_id, dict(scores))
    return summary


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


def compare(settings: Settings, network: str, scenario_name: str, seed: int, duration: int) -> str:
    """Run fixed-timer then adaptive on identical demand; return the comparison table."""
    scenario = _scenario(network, scenario_name, seed, duration)
    routes = DemandGenerator(settings).generate_routes(scenario)
    fixed = run_once(settings, scenario, ControlMode.FIXED_TIMER, RunId(1), routes)
    adaptive = run_once(settings, scenario, ControlMode.ADAPTIVE, RunId(2), routes)
    title = (
        f"SYNCHRO compare | network {network} | scenario {scenario.demand_type.value} | "
        f"seed {seed} | {duration} s"
    )
    return format_comparison(title, fixed, adaptive)


# ---------------------------------------------------------------------------------------- main
def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m synchro.cli", description=__doc__)
    p.add_argument("-v", "--verbose", action="store_true", help="debug logging (every decision)")
    sub = p.add_subparsers(dest="command", required=True)

    b = sub.add_parser("build-networks", help="build every SUMO network from source")
    b.add_argument("--only", choices=NETWORKS)

    for name in ("run", "compare"):
        c = sub.add_parser(name, help=f"{name} a scenario")
        c.add_argument("--network", required=True, choices=NETWORKS)
        c.add_argument("--scenario", required=True, choices=sorted(SCENARIOS))
        c.add_argument("--seed", type=int, required=True)
        c.add_argument("--duration", type=int, default=DEFAULT_DURATION_SEC)
        if name == "run":
            c.add_argument("--mode", required=True, choices=sorted(MODES))
            c.add_argument("--speed", choices=[s.value for s in RunSpeed], default="max")
            c.add_argument("--gui", action="store_true", help="use sumo-gui (visual debugging)")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point; returns the process exit code."""
    args = _parser().parse_args(argv)
    configure_logging(args.verbose)
    settings = get_settings()
    try:
        if args.command == "build-networks":
            build_networks(settings, args.only)
        elif args.command == "run":
            scenario = _scenario(args.network, args.scenario, args.seed, args.duration)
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
            )
            _out(f"SYNCHRO run | {scenario.name} | {mode.value} | {args.duration} s\n")
            _out("\n".join(f"{label:<24}{value:>12}" for label, value in _summary_rows(summary)))
        else:
            _out(compare(settings, args.network, args.scenario, args.seed, args.duration))
    except SynchroError as e:
        log.error("%s: %s", type(e).__name__, e.message)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
