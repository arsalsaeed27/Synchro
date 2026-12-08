"""AnalyticsService: adaptive versus fixed-timer for completed runs; ReportExporter: CSV and PDF."""

from __future__ import annotations

import csv
import dataclasses
import io
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from synchro.domain import value_objects as vo
from synchro.domain.entities import ComparisonResult, SimulationRun
from synchro.domain.enums import ControlMode, Role, RunSpeed, RunStatus
from synchro.errors import ConflictError, NotFoundError, SimulationError
from synchro.ids import RunId
from synchro.repositories.entity_repositories import ComparisonRepository, RunRepository
from synchro.services.scenario_service import incident_data
from synchro.services.simulation_service import RunOptions, SimulationService

MAY_START_BASELINE: Final = frozenset({Role.ADMIN, Role.ANALYST})
# (API name, RunSummary field, label)
METRICS: Final = (
    ("waiting_time", "avg_waiting_time_sec", "Average waiting time (s)"),
    ("queue", "avg_queue_length", "Average queue (veh)"),
    ("max_queue", "max_queue_length", "Maximum queue (veh)"),
    ("travel_time", "avg_travel_time_sec", "Average travel time (s)"),
    ("throughput", "throughput_veh", "Throughput (veh/h)"),
)


@dataclass(frozen=True, slots=True)
class Comparison:
    """A stored comparison with both runs' results."""

    row: ComparisonResult
    adaptive_run: SimulationRun
    baseline_run: SimulationRun
    adaptive: vo.RunSummary
    fixed: vo.RunSummary
    incidents_differ: bool  # live incidents were injected into only one of the two runs

    def change_pct(self) -> dict[str, float | None]:
        """Same keys and rounding as ``compare --all --json``."""
        changes: dict[str, float | None] = {}
        for name, field, _ in METRICS:
            value = vo.ComparisonResult.percent_change(
                getattr(self.adaptive, field), getattr(self.fixed, field)
            )
            changes[name] = round(value, 2) if math.isfinite(value) else None
        return changes


@dataclass(frozen=True, slots=True)
class BaselinePending:
    """The other run is not finished yet."""

    run_id: RunId
    status: RunStatus


def summary_value(run: SimulationRun) -> vo.RunSummary:
    """The stored summary as the domain value object (so the same comparison code is used)."""
    s = run.summary
    if s is None:
        raise SimulationError(f"Run {run.id} is completed but has no summary", run_id=RunId(run.id))
    return vo.RunSummary(**{f.name: getattr(s, f.name) for f in dataclasses.fields(vo.RunSummary)})


class AnalyticsService:
    """Compare a run with its counterpart of the same scenario and seed."""

    def __init__(
        self, runs: RunRepository, comparisons: ComparisonRepository, simulation: SimulationService
    ) -> None:
        self._runs = runs
        self._comparisons = comparisons
        self._simulation = simulation

    def compare(self, run_id: int, role: Role, user_id: int) -> Comparison | BaselinePending:
        """The comparison, or the pending counterpart run.

        404 for an unknown run, or for a VIEWER when there is no counterpart to compare with;
        409 when the run itself has not completed. ADMIN/ANALYST start a missing counterpart.
        """
        run = self._runs.require(run_id)
        if run.status is not RunStatus.COMPLETED:
            raise ConflictError(
                f"Run {run_id} is {run.status.value}; only completed runs can be compared",
                run_id=RunId(run_id),
            )
        other_mode = (
            ControlMode.FIXED_TIMER
            if run.control_mode is ControlMode.ADAPTIVE
            else ControlMode.ADAPTIVE
        )
        seed = run.scenario.random_seed
        options: RunOptions = {"auto_incidents": run.auto_incidents, "weather": run.weather}
        other = self._runs.find_baseline(run.scenario_id, seed, other_mode, **options)
        if other is None:
            pending = self._runs.find_baseline(
                run.scenario_id,
                seed,
                other_mode,
                (RunStatus.QUEUED, RunStatus.RUNNING),
                **options,
            )
            if pending is None:
                if role not in MAY_START_BASELINE:
                    raise NotFoundError(f"No {other_mode.value} run to compare run {run_id} with")
                pending = self._simulation.start_run(
                    run.scenario_id, other_mode, RunSpeed.MAX, user_id, **options
                )
            return BaselinePending(RunId(pending.id), pending.status)
        adaptive, baseline = (
            (run, other) if run.control_mode is ControlMode.ADAPTIVE else (other, run)
        )
        row = self._comparisons.find_pair(adaptive.id, baseline.id) or self._store(
            adaptive, baseline
        )
        return self._build(row)

    def _store(self, adaptive: SimulationRun, baseline: SimulationRun) -> ComparisonResult:
        result = vo.ComparisonResult.of(summary_value(adaptive), summary_value(baseline))
        values = {
            f.name: (v if math.isfinite(v := getattr(result, f.name)) else None)
            for f in dataclasses.fields(result)
        }
        return self._comparisons.add(
            ComparisonResult(adaptive_run_id=adaptive.id, baseline_run_id=baseline.id, **values)
        )

    def _build(self, row: ComparisonResult) -> Comparison:
        adaptive = self._runs.require(row.adaptive_run_id)
        baseline = self._runs.require(row.baseline_run_id)

        def signature(run: SimulationRun) -> list[tuple[str, str, int]]:
            return sorted(
                (d.type.value, d.target_edge_id, d.duration_sec)
                for d in map(incident_data, self._simulation.incidents(run.id))
            )

        return Comparison(
            row,
            adaptive,
            baseline,
            summary_value(adaptive),
            summary_value(baseline),
            incidents_differ=signature(adaptive) != signature(baseline),
        )

    def get_comparison(self, comparison_id: int) -> Comparison:
        """A stored comparison (404)."""
        return self._build(self._comparisons.require(comparison_id))


class ReportExporter:
    """Render a comparison as a downloadable file."""

    def rows(self, c: Comparison) -> Sequence[tuple[str, float, float, float | None]]:
        """(label, fixed, adaptive, change %) per metric."""
        changes = c.change_pct()
        return [
            (label, getattr(c.fixed, field), getattr(c.adaptive, field), changes[name])
            for name, field, label in METRICS
        ]

    def _heading(self, c: Comparison) -> list[tuple[str, str]]:
        scenario = c.adaptive_run.scenario
        return [
            ("Scenario", scenario.name),
            ("Network", scenario.network.name),
            ("Demand", scenario.demand_type.value),
            ("Seed", str(scenario.random_seed)),
            ("Duration (s)", str(scenario.duration_sec)),
            ("Adaptive run", str(c.adaptive_run.id)),
            ("Fixed-timer run", str(c.baseline_run.id)),
        ]

    def to_csv(self, c: Comparison) -> bytes:
        """UTF-8 CSV with a BOM so Excel reads it correctly."""
        out = io.StringIO()
        writer = csv.writer(out)
        for key, value in self._heading(c):
            # a leading = + - @ would be run as a formula by a spreadsheet
            writer.writerow([key, f"'{value}" if value[:1] in "=+-@" else value])
        writer.writerow([])
        writer.writerow(["Metric", "Fixed-timer", "Adaptive", "Change %"])
        for label, fixed, adaptive, change in self.rows(c):
            writer.writerow([label, fixed, adaptive, "" if change is None else change])
        return out.getvalue().encode("utf-8-sig")

    def to_pdf(self, c: Comparison) -> bytes:
        """A one-page A4 report."""
        buffer = io.BytesIO()
        styles = getSampleStyleSheet()
        grid = TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
            ]
        )
        results = [["Metric", "Fixed-timer", "Adaptive", "Change %"]] + [
            [label, f"{fixed:g}", f"{adaptive:g}", "n/a" if change is None else f"{change:+.1f}"]
            for label, fixed, adaptive, change in self.rows(c)
        ]
        story = [
            Paragraph("SYNCHRO comparison report", styles["Title"]),
            Table([list(item) for item in self._heading(c)], hAlign="LEFT"),
            Spacer(1, 16),
            Table(results, style=grid, hAlign="LEFT"),
            Spacer(1, 12),
            Paragraph("Change = (adaptive − fixed) / fixed.", styles["Normal"]),
        ]
        SimpleDocTemplate(buffer, pagesize=A4, title="SYNCHRO comparison").build(story)
        return buffer.getvalue()
