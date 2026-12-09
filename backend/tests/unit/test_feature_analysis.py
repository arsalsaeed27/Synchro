"""Inputs of the per-feature comparisons."""

from __future__ import annotations

from dataclasses import replace

import pytest

from synchro.domain.enums import DemandType, IncidentType
from synchro.runtime.feature_analysis import (
    CONTROL,
    F3_NETWORKS,
    F4_DURATION,
    F4_START,
    coordination_inputs,
    isolated_incidents,
    percent,
)
from synchro.runtime.incident_impact import WINDOW_SEC


@pytest.mark.parametrize("network", F3_NETWORKS)
@pytest.mark.parametrize("demand", list(DemandType))
def test_coordination_pair_differs_only_in_coordination(network: str, demand: DemandType) -> None:
    on, off = coordination_inputs(network, demand)
    assert on.coordination_enabled and not off.coordination_enabled
    assert replace(off, coordination_enabled=True) == on
    assert (on.random_seed, on.duration_sec) == (2026, 3600)


def test_one_isolated_incident_per_type_with_full_windows() -> None:
    cases = isolated_incidents()
    kinds = {k for k, _ in cases}
    assert kinds - {CONTROL} == {t.value for t in IncidentType} - {
        "LANE_CLOSURE",
        "SPEED_RESTRICTION",
        "LOCAL_RAIN",
        "SMOG",
        "ROAD_BLOCKAGE",  # the old closure: only read from old rows
    }
    assert CONTROL in kinds
    for _, incident in cases:
        assert F4_START >= WINDOW_SEC
        assert incident.end_at_sec + WINDOW_SEC <= F4_DURATION


def test_percent() -> None:
    assert (percent(15, 10), percent(None, 10), percent(1, 0)) == (50.0, None, None)
