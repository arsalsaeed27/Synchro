r"""Fixed timer against adaptive control on synchro_town at a given start time (one-hour runs).

Run from the repository root, once per case or all together, for example::

    backend\\.venv\\Scripts\\python.exe scripts\\compare_by_hour.py run 08:00 ADAPTIVE 9500 out.jsonl
    backend\.venv\Scripts\python.exe scripts\compare_by_hour.py report out.jsonl

``run`` appends one JSON line; ``report`` turns the lines into the table of
``docs/analysis/optimised-baseline.md``. Seed 2026, rush-hour demand, 3600 s, coordination on.
"""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

from synchro.config import get_settings
from synchro.demand_profile import minutes
from synchro.domain.enums import ControlMode, DemandType
from synchro.domain.value_objects import ScenarioSpec
from synchro.ids import RunId
from synchro.runtime.comparison import run_once
from synchro.sim.demand_generator import DemandGenerator


def run(clock: str, mode: ControlMode, port: int, out: Path) -> None:
    """Run one case and append its figures to ``out``."""
    settings = get_settings()
    settings = settings.model_copy(
        update={"traci_base_port": port, "runs_dir": settings.runs_dir / f"hourly{port}"}
    )
    scenario = ScenarioSpec(
        "hourly", "synchro_town", DemandType.RUSH_HOUR, 3600, 2026,
        start_min=minutes(clock), coordination_enabled=True,
    )  # fmt: skip
    routes = DemandGenerator(settings).generate_routes(scenario)
    summary = run_once(settings, scenario, mode, RunId(1), routes)
    line = {"start": clock, "mode": mode.value, **dataclasses.asdict(summary)}
    with out.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(line) + "\n")


def report(lines: Path) -> str:
    """The markdown table for the cases in ``lines``."""
    rows = [json.loads(x) for x in lines.read_text(encoding="utf-8").splitlines() if x]
    out = [
        "| Start | Metric | Fixed timer | Adaptive | Change |",
        "|---|---|---|---|---|",
    ]
    for clock in sorted({r["start"] for r in rows}):
        fixed = next(r for r in rows if r["start"] == clock and r["mode"] == "FIXED_TIMER")
        adaptive = next(r for r in rows if r["start"] == clock and r["mode"] == "ADAPTIVE")
        for key, label in (
            ("avg_waiting_time_sec", "Avg wait (s)"),
            ("avg_queue_length", "Avg queue"),
            ("avg_travel_time_sec", "Travel (s)"),
            ("vehicles_completed", "Completed"),
        ):
            f, a = fixed[key], adaptive[key]
            change = f"{(a - f) / f * 100:+.0f} %" if f else "–"
            out.append(f"| {clock} | {label} | {f:g} | {a:g} | {change} |")
    return "\n".join(out)


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(sys.argv[2], ControlMode(sys.argv[3]), int(sys.argv[4]), Path(sys.argv[5]))
    else:
        print(report(Path(sys.argv[2])))
