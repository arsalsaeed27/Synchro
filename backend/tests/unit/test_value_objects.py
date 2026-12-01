"""TimingLimits: defaults, immutability and validation."""

from __future__ import annotations

import dataclasses

import pytest

from synchro.domain.value_objects import TimingLimits
from synchro.errors import DomainValidationError


def test_defaults_match_spec() -> None:
    limits = TimingLimits()
    assert (limits.min_green, limits.max_green) == (10, 60)
    assert (limits.yellow, limits.all_red) == (3, 2)
    assert (limits.decision_interval, limits.extend_step) == (5, 5)
    assert limits.clearance == 5


def test_is_frozen() -> None:
    limits = TimingLimits()
    with pytest.raises(dataclasses.FrozenInstanceError):
        limits.min_green = 5  # type: ignore[misc]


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
def test_rejects_invalid_values(kwargs: dict[str, object]) -> None:
    with pytest.raises(DomainValidationError):
        TimingLimits(**kwargs)  # type: ignore[arg-type]


def test_min_equal_max_is_allowed() -> None:
    assert TimingLimits(min_green=30, max_green=30).max_green == 30
