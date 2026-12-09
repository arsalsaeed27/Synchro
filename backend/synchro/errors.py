"""Exception hierarchy for SYNCHRO (ARCHITECTURE.md section 5).

Every error the application raises on purpose is a ``SynchroError`` subclass, so the API layer can map
it to one HTTP status in a single place (``api/error_handlers.py``) and the response body can always be
``{"error": <class name>, "message": <text>, "run_id"?: <int>}``.
"""

from __future__ import annotations

from synchro.ids import RunId


# SC: exception handling — one custom root class; callers catch by category, not by message text.
class SynchroError(Exception):
    """Root of all deliberate SYNCHRO errors; carries a human message and an optional run id."""

    def __init__(self, message: str, *, run_id: RunId | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.run_id = run_id

    def to_body(self) -> dict[str, str | int]:
        """Return the JSON error body shared by every API error response."""
        body: dict[str, str | int] = {"error": type(self).__name__, "message": self.message}
        if self.run_id is not None:
            body["run_id"] = self.run_id
        return body


class DomainValidationError(SynchroError):
    """Input breaks a domain rule (bad scenario parameters, invalid timing limits, …) → 422."""


class InvalidTargetError(DomainValidationError):
    """An incident targets an edge or lane that does not exist in the run's network → 422."""


class NotFoundError(SynchroError):
    """A requested entity does not exist → 404."""


class ConflictError(SynchroError):
    """The request conflicts with the current state of a resource → 409."""


class RunNotActiveError(ConflictError):
    """The operation needs a RUNNING simulation run, but the run is not running → 409."""


class UsernameTakenError(ConflictError):
    """A user with this username already exists → 409."""


class CapacityExceededError(SynchroError):
    """Too many simulation runs are active at once → 429."""


class TooManyAttemptsError(CapacityExceededError):
    """Too many failed logins from one client → 429 (login throttling)."""


class AuthError(SynchroError):
    """Missing, invalid or expired credentials → 401."""


class PermissionDeniedError(SynchroError):
    """The authenticated user's role is not allowed to do this → 403."""


class SimulationError(SynchroError):
    """SUMO or TraCI failed while running a simulation; the run is marked FAILED → 500."""


class SumoStartError(SimulationError):
    """The SUMO process (or a SUMO tool) could not be found or started."""


class UnknownMessageError(SimulationError):
    """A process received a command or event of a type it does not know → 500."""


# SC: exception hierarchy — a refused command is its own subclass, so callers can contain it while
# a lost connection (TraciConnectionError, a sibling) still ends the run.
class SimulatorCommandError(SimulationError):
    """SUMO refused one command (an unknown type, a lane that cannot be used, ...).

    The run can go on: the incident that issued it is dropped and the failure is recorded.
    """


class TraciConnectionError(SimulationError):
    """The TraCI connection to SUMO broke; one reconnect is attempted before the run fails."""
