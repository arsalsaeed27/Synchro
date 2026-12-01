"""Immutable value objects shared by the control layer, the runner and the API.

Value objects are frozen dataclasses: once built they cannot change, so they are safe to share between
controllers and to send across process boundaries.
"""

from __future__ import annotations

from dataclasses import dataclass, fields

from synchro.errors import DomainValidationError


# SC: immutability — frozen dataclass; assigning a field raises dataclasses.FrozenInstanceError
# (Java equivalent: a final class with private final fields and no setters, or a record).
@dataclass(frozen=True, slots=True)
class TimingLimits:
    """Signal timing limits (seconds) that every controller decision must respect.

    The single source of these numbers; ``Settings.timing`` holds the active instance.
    """

    min_green: int = 10
    max_green: int = 60
    yellow: int = 3
    all_red: int = 2
    decision_interval: int = 5
    extend_step: int = 5

    def __post_init__(self) -> None:
        for field in fields(self):
            name = field.name
            value = getattr(self, name)
            # SC: casting rules — bool is a subclass of int in Python, so reject it explicitly.
            if isinstance(value, bool) or not isinstance(value, int):
                raise DomainValidationError(f"TimingLimits.{name} must be an int, got {value!r}")
            if value <= 0:
                raise DomainValidationError(f"TimingLimits.{name} must be positive, got {value}")
        if self.min_green > self.max_green:
            raise DomainValidationError(
                f"TimingLimits.min_green ({self.min_green}) must not exceed "
                f"max_green ({self.max_green})"
            )

    @property
    def clearance(self) -> int:
        """Seconds of yellow plus all-red that pad every phase switch."""
        return self.yellow + self.all_red
