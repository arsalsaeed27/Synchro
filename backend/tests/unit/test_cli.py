"""CLI helpers: comparison table, UTF-8 streams, argument parsing, run-id log tagging."""

from __future__ import annotations

import io
import logging

import pytest

from synchro import cli
from synchro.domain.value_objects import RunSummary
from synchro.ids import RunId
from synchro.logging_context import RunIdFilter, current_run_id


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
