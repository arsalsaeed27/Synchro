"""CLI helpers: comparison table, UTF-8 streams, argument parsing, run-id log tagging."""

from __future__ import annotations

import dataclasses
import io
import json
import logging
from pathlib import Path

import pytest

from synchro import cli
from synchro.domain.enums import DemandType
from synchro.domain.incidents import (
    DemandSurge,
    EmergencyVehicle,
    LaneClosure,
    RoadBlockage,
    SpeedRestriction,
)
from synchro.domain.value_objects import RunSummary, ScenarioSpec
from synchro.errors import DomainValidationError
from synchro.ids import RunId
from synchro.logging_context import RunIdFilter, current_run_id
from synchro.runtime.comparison import ComparisonRecord


def test_comparison_table() -> None:
    fixed = RunSummary(20.0, 10.0, 40, 80.0, 2000, 2000, 3600)
    adaptive = RunSummary(10.0, 5.0, 20, 60.0, 2100, 2100, 3600)
    table = cli.format_comparison("title", fixed, adaptive)
    assert "Avg waiting time (s)              20.0        10.0     -50.0%" in table
    assert "Throughput (veh/h)                2000        2100      +5.0%" in table
    for label in ("Avg queue", "Max queue", "Avg travel time"):
        assert label in table


def test_use_utf8_fixes_cp1252_streams() -> None:
    """BUG-005 regression: '→' and '–' must survive a Windows ANSI-code-page stream."""
    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding="cp1252")
    cli.use_utf8(stream)
    stream.write("SWITCH → N–S")
    stream.flush()
    assert raw.getvalue().decode("utf-8") == "SWITCH → N–S"


def test_parse_incident() -> None:
    closure = cli.parse_incident("lane_closure:eb_j2_u:600:300:1", 1)
    assert isinstance(closure, LaneClosure)
    assert (closure.target_edge_id, closure.start_at_sec, closure.duration_sec) == (
        "eb_j2_u",
        600,
        300,
    )
    assert closure.lane_index == 1
    slow = cli.parse_incident("speed_restriction:e:0:60:18", 2)
    assert isinstance(slow, SpeedRestriction)
    assert slow.max_speed_mps == pytest.approx(5.0)
    surge = cli.parse_incident("demand_surge:e:0:60:3", 3)
    assert isinstance(surge, DemandSurge) and surge.severity == 3.0
    ambulance = cli.parse_incident("ambulance:eb_j2_u:300", 4)
    assert isinstance(ambulance, EmergencyVehicle) and ambulance.incident_id == 4
    assert isinstance(cli.parse_incident("road_blockage:e", 5), RoadBlockage)


@pytest.mark.parametrize(
    "text",
    ["", "meteor:e", "road_blockage", "lane_closure:e:x", "ambulance:e:1:2:3", "a:b:1:2:3:4"],
)
def test_parse_incident_rejects(text: str) -> None:
    with pytest.raises(DomainValidationError):
        cli.parse_incident(text, 1)


def test_parser_requires_known_choices() -> None:
    args = cli._parser().parse_args(
        ["compare", "--network", "demo_junction", "--scenario", "rush_hour", "--seed", "2026"]
    )
    assert (args.network, args.scenario, args.seed, args.duration) == (
        "demo_junction",
        "rush_hour",
        2026,
        3600,
    )
    with pytest.raises(SystemExit):
        cli._parser().parse_args(
            ["run", "--network", "x", "--scenario", "rush_hour", "--seed", "1"]
        )


def test_run_id_filter_uses_context() -> None:
    record = logging.LogRecord("x", logging.INFO, __file__, 1, "msg", None, None)
    RunIdFilter().filter(record)
    assert record.run_id == "-"  # type: ignore[attr-defined]
    token = current_run_id.set(RunId(42))
    try:
        record = logging.LogRecord("x", logging.INFO, __file__, 1, "msg", None, None)
        RunIdFilter().filter(record)
        assert record.run_id == 42  # type: ignore[attr-defined]
    finally:
        current_run_id.reset(token)


def _record() -> ComparisonRecord:
    scenario = ScenarioSpec("s", "demo_junction", DemandType.ROUTINE, 600, 7)
    fixed = RunSummary(20.0, 10.0, 40, 80.0, 2000, 333, 600)
    adaptive = RunSummary(10.0, 0.0, 20, 60.0, 2100, 350, 600)
    return ComparisonRecord(scenario, fixed, adaptive)


def test_comparison_record_to_dict() -> None:
    data = _record().to_dict()
    assert (data["network"], data["scenario"]) == ("demo_junction", "ROUTINE")
    assert data["change_pct"]["waiting_time"] == -50.0
    assert data["change_pct"]["queue"] == -100.0
    assert data["fixed"]["avg_waiting_time_sec"] == 20.0


def test_change_from_zero_is_null_in_json() -> None:
    zero = dataclasses.replace(_record(), fixed=RunSummary(0.0, 1.0, 1, 1.0, 1, 1, 600))
    assert zero.to_dict()["change_pct"]["waiting_time"] is None


def test_write_json_is_deterministic(tmp_path: Path) -> None:
    first, second = tmp_path / "a" / "r.json", tmp_path / "b.json"
    cli.write_json(first, [_record()], True)
    cli.write_json(second, [_record()], True)
    assert first.read_bytes() == second.read_bytes()
    document = json.loads(first.read_text(encoding="utf-8"))
    assert (document["seed"], document["duration_sec"], document["coordination"]) == (7, 600, True)
    assert len(document["comparisons"]) == 1


@pytest.mark.parametrize(
    "argv",
    [
        ["compare", "--network", "demo_junction"],
        ["compare", "--all", "--incident", "road_blockage:eb_j2_u"],
    ],
)
def test_compare_argument_errors_give_exit_code_1(argv: list[str]) -> None:
    assert cli.main(argv) == 1


def test_compare_all_runs_the_requested_grid(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    seen: list[tuple[str, str, int]] = []

    def fake(settings: object, scenario: ScenarioSpec, incidents: object = ()) -> ComparisonRecord:
        seen.append((scenario.network, scenario.demand_type.value, scenario.random_seed))
        return dataclasses.replace(_record(), scenario=scenario)

    monkeypatch.setattr(cli, "compare_scenario", fake)
    out = tmp_path / "all.json"
    assert cli.main(["compare", "--all", "--scenario", "uneven", "--json", str(out)]) == 0
    assert seen == [(n, "UNEVEN", 2026) for n in cli.NETWORKS]
    assert len(json.loads(out.read_text(encoding="utf-8"))["comparisons"]) == 3
    assert capsys.readouterr().out.count("SYNCHRO compare |") == 3
