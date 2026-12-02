"""Hypothesis: the scenario validators accept exactly the documented ranges."""

from __future__ import annotations

import math
from typing import Any, cast

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from pydantic import ValidationError

from synchro.api import schemas
from synchro.config import Settings, get_settings
from synchro.domain.enums import DemandType, IncidentType
from synchro.domain.network_spec import NetworkSpec, load_network
from synchro.domain.value_objects import DEFAULT_VEHICLE_MIX, TimingLimits
from synchro.errors import DomainValidationError
from synchro.services.incident_rules import IncidentData, resolve, validate_timing
from synchro.services.scenario_service import MAX_SEED, ScenarioInput, ScenarioService

TYPES = sorted(DEFAULT_VEHICLE_MIX)
LIMITS = TimingLimits()


class Networks:
    def simulation_spec(self, network_id: int) -> NetworkSpec:
        return load_network(get_settings().networks_dir, "demo_junction")


SERVICE = ScenarioService(
    cast(Any, None), cast(Any, None), cast(Any, Networks()), Settings(_env_file=None)
)


def request(**changes: Any) -> ScenarioInput:
    values: dict[str, Any] = {
        "name": "p",
        "network_id": 1,
        "demand_type": DemandType.ROUTINE,
        "duration_sec": 900,
        "random_seed": 1,
    }
    return ScenarioInput(**{**values, **changes})


def accepted(data: ScenarioInput) -> bool:
    try:
        SERVICE.validate(data)
    except DomainValidationError:
        return False
    return True


weights = st.lists(st.floats(0, 1000), min_size=len(TYPES), max_size=len(TYPES)).filter(
    lambda w: sum(w) > 0.1
)


def normalised(values: list[float]) -> dict[str, float]:
    total = math.fsum(values)
    return {t: v / total for t, v in zip(TYPES, values, strict=True)}


@given(weights)
def test_every_normalised_mix_is_accepted(values: list[float]) -> None:
    spec, _ = SERVICE.validate(request(vehicle_mix=normalised(values)))
    assert math.fsum(spec.vehicle_mix.values()) == pytest.approx(1.0, abs=0.001)


@given(weights, st.floats(0, 0.99) | st.floats(1.01, 5))
def test_a_mix_that_does_not_sum_to_one_is_rejected(values: list[float], factor: float) -> None:
    mix = {t: v * factor for t, v in normalised(values).items()}
    assert not accepted(request(vehicle_mix=mix))


@given(weights, st.sampled_from(TYPES), st.floats(0.001, 1))
def test_a_negative_share_is_rejected(values: list[float], vtype: str, amount: float) -> None:
    mix = normalised(values)
    other = TYPES[(TYPES.index(vtype) + 1) % len(TYPES)]
    mix[other] += mix[vtype] + amount  # the sum stays 1: only the sign is wrong
    mix[vtype] = -amount
    assert not accepted(request(vehicle_mix=mix))


@given(st.text(min_size=1).filter(lambda t: t not in DEFAULT_VEHICLE_MIX))
def test_an_unknown_vehicle_type_is_rejected(vtype: str) -> None:
    assert not accepted(request(vehicle_mix={vtype: 1.0}))


@given(st.integers(-100_000, 100_000))
@example(59)
@example(60)
@example(7200)
@example(7201)
def test_duration_range(duration: int) -> None:
    assert accepted(request(duration_sec=duration)) == (LIMITS.max_green <= duration <= 7200)


@given(st.integers(-(2**40), 2**40))
@example(-1)
@example(0)
@example(MAX_SEED)
@example(MAX_SEED + 1)
def test_seed_range(seed: int) -> None:
    assert accepted(request(random_seed=seed)) == (0 <= seed <= MAX_SEED)


@given(st.integers(-100, 5000), st.integers(-100, 5000), st.integers(60, 3600))
def test_incident_timing(start: int, duration: int, scenario: int) -> None:
    data = IncidentData(IncidentType.ROAD_BLOCKAGE, "e", start, duration)
    ok = 0 <= start < scenario and LIMITS.decision_interval <= duration <= 3600
    if ok:
        validate_timing(data, scenario, LIMITS)
    else:
        with pytest.raises(DomainValidationError):
            validate_timing(data, scenario, LIMITS)


@pytest.mark.parametrize(
    ("kind", "low", "high"),
    [(IncidentType.DEMAND_SURGE, 1.0, 10.0), (IncidentType.SPEED_RESTRICTION, 5.0, 50.0)],
)
@given(severity=st.floats(-100, 100))
@example(severity=1.0)
@example(severity=5.0)
@example(severity=10.0)
@example(severity=50.0)
def test_severity_range(kind: IncidentType, low: float, high: float, severity: float) -> None:
    data = IncidentData(kind, "e", 0, 60, severity)
    # a surge multiplier of exactly 1 changes nothing, so that bound is excluded
    above = severity > low if kind is IncidentType.DEMAND_SURGE else severity >= low
    if above and severity <= high:
        assert resolve(data).severity == severity
    else:
        with pytest.raises(DomainValidationError):
            resolve(data)


@given(st.text() | st.booleans() | st.floats(allow_nan=False))
def test_the_api_does_not_convert_other_types_to_an_integer(value: object) -> None:
    # SC: type conversion — "900", True and 900.0 are refused, not coerced
    body = {
        "name": "p",
        "network_id": 1,
        "demand_type": "ROUTINE",
        "duration_sec": value,
        "random_seed": 1,
    }
    with pytest.raises(ValidationError):
        schemas.ScenarioCreate.model_validate(body)
