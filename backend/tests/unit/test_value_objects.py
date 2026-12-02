"""Value objects: defaults, immutability (fields AND contents), defensive copies, validation."""

from __future__ import annotations

import dataclasses
import pickle
from typing import Any

import pytest

from synchro.domain.enums import DemandType
from synchro.domain.value_objects import (
    DEFAULT_VEHICLE_MIX,
    ComparisonResult,
    JunctionState,
    NetworkState,
    PhaseCommand,
    RunSummary,
    ScenarioSpec,
    ScoreWeights,
    TimingLimits,
)
from synchro.errors import DomainValidationError
from synchro.ids import TlsId


def _state(**kw: Any) -> JunctionState:
    base: dict[str, Any] = {
        "tls_id": TlsId("C"),
        "queues": {"E": 3, "W": 1},
        "waits": {"E": 12.0, "W": 0.0},
        "arrivals": {"E": 2, "W": 0},
        "current_phase": 0,
        "elapsed_green_sec": 12.0,
        "phase_count": 2,
    }
    base.update(kw)
    return JunctionState(**base)


def _scenario(**kw: Any) -> ScenarioSpec:
    base: dict[str, Any] = {
        "name": "s",
        "network": "demo_junction",
        "demand_type": DemandType.ROUTINE,
        "duration_sec": 600,
        "random_seed": 1,
    }
    base.update(kw)
    return ScenarioSpec(**base)


# ----------------------------------------------------------------------------- TimingLimits
def test_timing_defaults_match_spec() -> None:
    limits = TimingLimits()
    assert (limits.min_green, limits.max_green) == (10, 60)
    assert (limits.yellow, limits.all_red) == (3, 2)
    assert (limits.decision_interval, limits.extend_step) == (5, 5)
    assert limits.clearance == 5


@pytest.mark.parametrize(
    "kwargs",
    [
        {"min_green": 0},
        {"yellow": -1},
        {"min_green": 61, "max_green": 60},
        {"all_red": True},
        {"max_green": 60.5},
    ],
)
def test_timing_rejects_invalid_values(kwargs: dict[str, object]) -> None:
    with pytest.raises(DomainValidationError):
        TimingLimits(**kwargs)  # type: ignore[arg-type]


def test_timing_min_equal_max_is_allowed() -> None:
    assert TimingLimits(min_green=30, max_green=30).max_green == 30


# ----------------------------------------------------------------------------- immutability
@pytest.mark.parametrize(
    ("obj", "field"),
    [
        (TimingLimits(), "min_green"),
        (ScoreWeights(), "queue"),
        (_state(), "current_phase"),
        (PhaseCommand("HOLD", 0, 5, "why"), "action"),
        (NetworkState({"e1": 0.5}), "link_occupancy"),
        (_scenario(), "random_seed"),
        (RunSummary(1.0, 2.0, 3, 4.0, 5, 6, 7), "throughput_veh"),
    ],
)
def test_value_objects_are_frozen(obj: object, field: str) -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(obj, field, 99)


def test_junction_state_contents_are_read_only() -> None:
    state = _state()
    with pytest.raises(TypeError):
        state.queues["E"] = 99  # type: ignore[index]


def test_junction_state_makes_a_defensive_copy() -> None:
    queues = {"E": 3}
    state = _state(queues=queues)
    queues["E"] = 100  # the caller keeps mutating its own dict ...
    assert state.queues["E"] == 3  # ... the value object is unaffected


def test_network_state_contents_are_read_only() -> None:
    net = NetworkState({"e1": 0.5})
    with pytest.raises(TypeError):
        net.link_occupancy["e1"] = 1.0  # type: ignore[index]


def test_value_objects_survive_pickling() -> None:
    """Needed to send them to/from worker processes (spawn on Windows)."""
    for obj in (_state(), NetworkState({"x": 0.2}), _scenario()):
        clone = pickle.loads(pickle.dumps(obj))
        assert clone == obj


@pytest.mark.parametrize(
    "kwargs",
    [
        {"current_phase": 2},
        {"current_phase": -1},
        {"elapsed_green_sec": -0.1},
        {"elapsed_green_sec": float("nan")},
        {"phase_count": 0},
    ],
)
def test_junction_state_validation(kwargs: dict[str, Any]) -> None:
    with pytest.raises(DomainValidationError):
        _state(**kwargs)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"action": "JUMP"},
        {"duration_sec": -1},
        {"duration_sec": 5.0},
        {"target_phase": True},
        {"reason": "  "},
    ],
)
def test_phase_command_validation(kwargs: dict[str, Any]) -> None:
    base: dict[str, Any] = {
        "action": "EXTEND",
        "target_phase": 0,
        "duration_sec": 5,
        "reason": "r",
    }
    base.update(kwargs)
    with pytest.raises(DomainValidationError):
        PhaseCommand(**base)


# ----------------------------------------------------------------------------- vehicle mix
def test_default_mix_sums_to_one() -> None:
    assert abs(sum(DEFAULT_VEHICLE_MIX.values()) - 1.0) < 1e-9


@pytest.mark.parametrize("total", [0.9991, 1.0, 1.0009])
def test_mix_within_tolerance_is_accepted(total: float) -> None:
    mix = {"car": total - 0.45, "motorcycle": 0.45}
    assert _scenario(vehicle_mix=mix).vehicle_mix["motorcycle"] == 0.45


@pytest.mark.parametrize("total", [0.9989, 1.0011, 0.5])
def test_mix_outside_tolerance_is_rejected(total: float) -> None:
    with pytest.raises(DomainValidationError, match="sum to 1"):
        _scenario(vehicle_mix={"car": total - 0.45, "motorcycle": 0.45})


@pytest.mark.parametrize(
    "mix",
    [
        {"car": 1.2, "motorcycle": -0.2},
        {"spaceship": 1.0},
        {"car": True},
    ],
)
def test_mix_rejects_bad_entries(mix: dict[str, Any]) -> None:
    with pytest.raises(DomainValidationError):
        _scenario(vehicle_mix=mix)


def test_scenario_rejects_non_positive_duration() -> None:
    with pytest.raises(DomainValidationError):
        _scenario(duration_sec=0)


def test_score_weights_reject_negative() -> None:
    with pytest.raises(DomainValidationError):
        ScoreWeights(queue=-1.0)


# ----------------------------------------------------------------------------- comparison
def test_percent_change() -> None:
    assert ComparisonResult.percent_change(50.0, 100.0) == -50.0
    assert ComparisonResult.percent_change(0.0, 0.0) == 0.0
    assert ComparisonResult.percent_change(1.0, 0.0) == float("inf")


def test_comparison_of_summaries() -> None:
    fixed = RunSummary(40.0, 10.0, 30, 100.0, 1000, 1000, 3600)
    adaptive = RunSummary(30.0, 8.0, 20, 90.0, 1100, 1100, 3600)
    cmp = ComparisonResult.of(adaptive, fixed)
    assert cmp.waiting_time_change_pct == pytest.approx(-25.0)
    assert cmp.queue_change_pct == pytest.approx(-20.0)
    assert cmp.travel_time_change_pct == pytest.approx(-10.0)
    assert cmp.throughput_change_pct == pytest.approx(10.0)
