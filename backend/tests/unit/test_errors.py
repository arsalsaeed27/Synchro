"""Exception hierarchy matches ARCHITECTURE.md section 5."""

from __future__ import annotations

import pytest

from synchro import errors
from synchro.ids import RunId


@pytest.mark.parametrize(
    ("child", "parent"),
    [
        (errors.DomainValidationError, errors.SynchroError),
        (errors.InvalidTargetError, errors.DomainValidationError),
        (errors.NotFoundError, errors.SynchroError),
        (errors.ConflictError, errors.SynchroError),
        (errors.RunNotActiveError, errors.ConflictError),
        (errors.UsernameTakenError, errors.ConflictError),
        (errors.CapacityExceededError, errors.SynchroError),
        (errors.AuthError, errors.SynchroError),
        (errors.PermissionDeniedError, errors.SynchroError),
        (errors.SimulationError, errors.SynchroError),
        (errors.SumoStartError, errors.SimulationError),
        (errors.TraciConnectionError, errors.SimulationError),
    ],
)
def test_hierarchy(child: type[errors.SynchroError], parent: type[errors.SynchroError]) -> None:
    assert issubclass(child, parent)


def test_body_without_run_id() -> None:
    err = errors.NotFoundError("Scenario 3 not found")
    assert err.to_body() == {
        "error": "NotFoundError",
        "message": "Scenario 3 not found",
    }


def test_body_with_run_id() -> None:
    err = errors.RunNotActiveError("Run 7 is not running", run_id=RunId(7))
    assert err.to_body() == {
        "error": "RunNotActiveError",
        "message": "Run 7 is not running",
        "run_id": 7,
    }
    assert str(err) == "Run 7 is not running"
